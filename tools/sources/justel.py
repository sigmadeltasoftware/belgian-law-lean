"""Adapter for Justel, the consolidated federal legislation: saved pages → neutral records.

This module reads HTML files from a local directory. It has no download code, because the
site disallows automated download of its act pages in `robots.txt`.

The only machine-readable reference in a Justel page is the amendment note, for example
`<W 2014-05-05/11, art. 87, 109; Inwerkingtreding : 01-01-2016>`. It cites the act with
dossier number 2014050511 and its article 87. Each such citation is one article relation.

Usage: python3 -m tools.sources.justel --html-dir justel-html --date 2026-12-10 --out . --results results/justel
"""
import argparse
import html as htmllib
import re
import sys
from pathlib import Path

from tools.records import ArtRelation, Document, Node, Snapshot

SOURCE = "justel"
RANKS = ("boek", "deel", "titel", "hoofdstuk", "afdeling", "onderafdeling")

DOSSIER = re.compile(r"Dossiernummer : (\d{10})")
NUMAC = re.compile(r"<strong>Nummer: </strong>\s*(\d+)")
ELI = re.compile(r"/eli/([^/\"'\s]+)/(\d{4})/(\d{2})/(\d{2})/\d+/justel")
REPEALED = re.compile(r"Opgeheven door [^)]*?Inwerkingtreding\s*:\s*(\d{2})-(\d{2})-(\d{4})")
TEXT_START = re.compile(r"<h2[^>]*id=\"text\"[^>]*>")
SECTION = re.compile(r"<h2[\s>]")
TITLE_ATTR = re.compile(r"title='[^']*'")
PART = re.compile(r"(?=<A NAME='(?:LNK\d+|Art\.[^']*)')")
HEADING = re.compile(r"<A NAME='LNK\d+'[^>]*>(.*?)<BR>", re.S | re.I)
ARTICLE = re.compile(r"<A NAME='Art\.([^']*)'")
DOSSIER_TOKEN = re.compile(r"\d{4}-\d{2}-\d{2}/\d+")
CITATION = re.compile(r"([A-Z][A-Za-z.]{0,8}) (?:<A [^>]*>)?(\d{4})-(\d{2})-(\d{2})/(\d+)(?:</A>)?\s*, art\. ?([^,;&<)]+)")
TAG = re.compile(r"<[^>]*>")
SUP = re.compile(r"<sup>.*?</sup>", re.S | re.I)


class JustelError(Exception):
    """A file is not a Justel act page, or the directory is not usable."""


def norm_label(s: str) -> str:
    """An article label in one form: `33bis.` → `33bis`, ` 129,4°` → `129`."""
    return s.split(",")[0].strip().rstrip(".").strip()


def _plain(fragment: str) -> str:
    return " ".join(htmllib.unescape(TAG.sub(" ", SUP.sub(" ", fragment))).split())


def parse_page(html: str, snapshot_date: str):
    """The document of one page, its citations as (act kind, dossier number, article label), and
    the number of dossier-number tokens in the text. Each token is a citation; if the citation
    pattern misses one, the two numbers differ and `tools/check_counts.py` reports it."""
    start = TEXT_START.search(html)
    dossier = DOSSIER.search(html)
    if not start or not dossier:
        raise JustelError("not a Justel act page: no dossier number or no text part")
    head, rest = html[:start.start()], html[start.end():]
    end = SECTION.search(rest)
    text = TITLE_ATTR.sub("", rest[:end.start()] if end else rest)

    sid = int(dossier.group(1))
    numac = NUMAC.search(head)
    eli = ELI.search(html)
    date = f"{eli.group(2)}-{eli.group(3)}-{eli.group(4)}" if eli else f"{str(sid)[:4]}-{str(sid)[4:6]}-{str(sid)[6:8]}"
    repealed = REPEALED.search(head)
    in_force = not (repealed and f"{repealed.group(3)}-{repealed.group(2)}-{repealed.group(1)}" <= snapshot_date)

    nodes, notes, stack, last_heading = [], [], [], 0   # stack: (rank, index + 1) of the open ranked headings
    for part in PART.split(text)[1:]:
        heading = HEADING.match(part)
        if part.startswith("<A NAME='LNK") and not heading:
            raise JustelError("a heading has no line end; the page format is not the expected one")
        if heading:
            label = _plain(heading.group(1))
            word = label.split(" ")[0].lower() if label else ""
            if word in RANKS:
                rank = RANKS.index(word)
                while stack and stack[-1][0] >= rank:
                    stack.pop()
                parent = stack[-1][1] if stack else 0
                stack.append((rank, len(nodes) + 1))
            else:
                parent = last_heading
            nodes.append(Node(len(nodes) + 1, "heading", label, parent, True, (), 0))
            last_heading = len(nodes)
        else:
            nodes.append(Node(len(nodes) + 1, "article", norm_label(ARTICLE.match(part).group(1)),
                              last_heading, True, (), 0))
        for kind, y, m, d, n, art in CITATION.findall(part):
            notes.append((kind, int(f"{y}{m}{d}{int(n):02d}"), norm_label(htmllib.unescape(art))))

    if not any(n.kind == "article" for n in nodes):
        raise JustelError("no article found; the page format is not the expected one")
    doc = Document(source=SOURCE, sid=sid, numac=int(numac.group(1)) if numac else 0,
                   type=eli.group(1) if eli else "", title="", date=date, federal=True,
                   has_content=True, in_force=in_force, nodes=tuple(nodes))
    return doc, notes, len(DOSSIER_TOKEN.findall(text))


def load(html_dir: Path, snapshot_date: str) -> Snapshot:
    files = sorted(Path(html_dir).glob("*.html"))
    if not files:
        raise JustelError(f"{html_dir}: no .html file")
    parsed = {}
    for path in files:
        try:
            doc, notes, tokens = parse_page(path.read_text(encoding="iso-8859-1"), snapshot_date)
        except JustelError as e:
            raise JustelError(f"{path.name}: {e}") from e
        if doc.sid in parsed:
            raise JustelError(f"{path.name}: dossier number {doc.sid} is in the directory two times")
        parsed[doc.sid] = (doc, notes, tokens)

    labels = {sid: {} for sid in parsed}
    for sid, (doc, _, _) in parsed.items():
        for node in doc.nodes:
            if node.kind == "article":
                labels[sid].setdefault(node.label, node.sid)

    rels = []
    for sid in sorted(parsed):
        for kind, target, nr in parsed[sid][1]:
            rels.append(ArtRelation(rid=len(rels) + 1, host=sid, host_ver=0, rtype=1, rtype_name=kind,
                                    target=target, art=labels.get(target, {}).get(nr, 0), ver=0, nr=nr))
    index = tuple(sorted(set(parsed) | {r.target for r in rels}))
    return Snapshot(SOURCE, snapshot_date, index, tuple(parsed[sid][0] for sid in sorted(parsed)), (),
                    tuple(rels), sum(1 for r in rels if r.target not in parsed),
                    source_art_rels=sum(p[2] for p in parsed.values()))


def main(argv=None) -> int:
    from tools import generate
    ap = argparse.ArgumentParser()
    ap.add_argument("--html-dir", default="justel-html")
    ap.add_argument("--date", required=True, help="the day the pages were saved, YYYY-MM-DD")
    ap.add_argument("--out", default=".")
    ap.add_argument("--results", default="results/justel")
    a = ap.parse_args(argv)
    try:
        snap = load(Path(a.html_dir), a.date)
    except JustelError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    counts = generate.write_all(snap, Path(a.out), Path(a.results))
    print({k: v for k, v in counts.items() if k != "relation_types"}, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
