"""Adapter for the `legalize-be` copy of Justel: Markdown files → neutral records.

`legalize-be` (https://github.com/legalize-dev/legalize-be) holds the consolidated Belgian
primary legislation of Justel in French: one Markdown file for each act, with YAML front matter.
This module reads a local clone. It has no download code: a clone of a public Git repository
does not touch the Justel site.

The only machine-readable reference is the amendment note, for example
`<L 2003-01-23/42, art. 62, 040; En vigueur : 13-03-2003>`. It cites article 62 of the act whose
dossier number is 2003-01-23/42. Each note gives one article relation.

Usage: python3 -m tools.sources.legalize --dir cache/legalize-be/be --date 2026-12-09 --out . --results results/justel
"""
import argparse
from collections import Counter
import re
import subprocess
import sys
from pathlib import Path

from tools.records import ArtRelation, Document, Node, Snapshot

SOURCE = "justel"
FEDERAL = ("loi", "constitution")

FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)
FIELD = re.compile(r'^(\w+): "(.*)"$', re.M)
DOSSIER = re.compile(r"(\d{4})-(\d{2})-(\d{2})/([0-9A-Z]+)")
ARTICLE = re.compile(r"^#{2,6} Art(?:icle|\.)\s+(\S+)", re.M)
PLAIN = re.compile(r"^Art(?:icle|\.)\s+(\S+)", re.M)   # an article line without heading: not read as an article
NOTE = re.compile(r"<[^<>\n]*>?")   # a note can lack its closing bracket
_KIND = r"([A-Z][A-Za-z0-9]{0,8})(?:\s\d+)?"   # `AR 80 1967-11-10/36`: the number of the decree is not kept
_CITED = r"(?:\[|%%)?(\d{4}-\d{2}-\d{2}/[0-9A-Z]+)(?:\]|%%)?"
# `L 2003-01-23/42, art. 62` — the act, then the article.
CITATION = re.compile(r"(?:^<|[\s('])(?:[A-Z][a-zé]+ par )?" + _KIND + r"\s+" + _CITED +
                      r"(?:\([^)]*\))?\s*,\s*art(?:icles?|\s*\.)?\s*([^,;>)]+)")
# `disposition modificative de l'art. 12 de L 1963-08-09/01` — the article, then the act.
# An "article modifié" in explanatory prose can precede a later numbered reference.
REVERSED = re.compile(r"art(?:icles?\b|\s*\.)(?!\s*modifiée?s?\b)\s*([^,;>)(]+?)(?:,[^<>;()]*?)?"
                      r"\s+(?:d(?:e|u|es)|dans)\s+(?:la\s+|le\s+|l')?" + _KIND +
                      r"\.?\s+" + _CITED)
DATE_ONLY = re.compile(r"(\d{4})-(\d{2})-(\d{2})/")
FIRST_ER = re.compile(r"^(\d+)er$")


class LegalizeError(Exception):
    """A file is not an act of the copy, or the directory is not usable."""


def norm_label(s: str) -> str:
    """An article label in one form: `1er.` → `1`, `120/1..` → `120/1`, `2 et 6` → `2`, `6, 1°` → `6`."""
    words = s.split(",")[0].split()
    if len(words) > 1 and words[0] in ("Art.", "Art", "Article"):   # the source repeats the article word
        words = words[1:]
    word = words[0] if words else ""
    word = word.rstrip(".")
    er = FIRST_ER.match(word)
    return er.group(1) if er else word


KIND_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def kind_id(kind: str) -> int:
    """The relation type id of an act kind: the base-62 value of its name. It depends on the name
    only, so a new kind in the copy changes no other id. A kind starts with a capital, so two
    names never give one id."""
    n = 0
    for ch in kind:
        n = n * 62 + KIND_DIGITS.index(ch)
    return n


def dossier_code(dossier: str) -> int:
    """A number for an act that is not in the copy: `2000-07-20/71` → 200007200071.
    A sequence with letters (`B5`) gets 1000 + its base-36 value. The code has twelve digits,
    so it is never a NUMAC, which has ten."""
    m = DOSSIER.fullmatch(dossier)
    seq = m.group(4)
    if seq.isdigit() and int(seq) >= 1000:
        raise LegalizeError(f"dossier number {dossier}: a sequence of four digits is not expected")
    if not seq.isdigit() and len(seq) != 2:
        raise LegalizeError(f"dossier number {dossier}: a sequence with letters must have two characters")
    return int("".join(m.groups()[:3])) * 10000 + (int(seq) if seq.isdigit() else 1000 + int(seq, 36))


def dossier_label(code: int) -> str:
    day, seq = divmod(code, 10000)
    ymd = f"{day:08d}"
    if seq >= 1000:
        q, r = divmod(seq - 1000, 36)
        digits = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        suffix = digits[q] + digits[r]
    else:
        suffix = f"{seq:02d}"
    return f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}/{suffix}"


def parse_file(text: str):
    """The document of one file, its dossier number, its citations as (act kind, dossier number,
    article label), and the number of dossier numbers inside amendment notes. That number comes
    from a pattern apart from the citation pattern; `tools/check_counts.py` compares the two."""
    front = FRONT.match(text)
    if not front:
        raise LegalizeError("no front matter")
    fields = dict(FIELD.findall(front.group(1)))
    dossier = DOSSIER.fullmatch(fields.get("dossier_number", "")) or DATE_ONLY.fullmatch(fields.get("dossier_number", ""))
    if not fields.get("identifier", "").isdigit() or not dossier:
        raise LegalizeError("no identifier or no dossier number in the front matter")
    key = fields["dossier_number"] if dossier.re is DOSSIER else None   # an incomplete number: no citation can reach the act
    body = text[front.end():]

    nodes = [Node(i + 1, "article", norm_label(label), 0, True, (), 0)
             for i, label in enumerate(ARTICLE.findall(body))]
    notes, tokens = [], 0
    for note in NOTE.findall(body):
        tokens += len(DOSSIER.findall(note))
        # One relation for each dossier number at most: a number that both patterns match counts once.
        by_token = {}
        for m in CITATION.finditer(note):
            by_token.setdefault(m.start(2), (m.start(), m.group(1), m.group(2), m.group(3)))
        for m in REVERSED.finditer(note):
            by_token.setdefault(m.start(3), (m.start(), m.group(2), m.group(3), m.group(1)))
        for _, kind, cited, art in sorted(by_token.values()):
            if norm_label(art):   # `art. , 044` names no article: a reference without article
                notes.append((kind, cited, norm_label(art)))

    sid = int(fields["identifier"])
    rank = fields.get("rank", "")
    doc = Document(source=SOURCE, sid=sid, numac=sid, type=rank, title="",
                   date="-".join(dossier.groups()[:3]), federal=rank in FEDERAL, has_content=bool(nodes),
                   in_force=fields.get("status") == "in_force", nodes=tuple(nodes))
    return doc, key, notes, tokens


def load(md_dir: Path, snapshot_date: str) -> Snapshot:
    files = sorted(Path(md_dir).glob("*.md"))
    if not files:
        raise LegalizeError(f"{md_dir}: no .md file")
    docs, by_dossier, cites, tokens = {}, {}, {}, 0
    for path in files:
        try:
            doc, dossier, notes, n = parse_file(path.read_text(encoding="utf-8"))
            for _, cited, _ in notes:
                dossier_code(cited)
        except (LegalizeError, UnicodeDecodeError) as e:
            raise LegalizeError(f"{path.name}: {e}") from e
        if (dossier and dossier in by_dossier) or doc.sid in docs:
            raise LegalizeError(f"{path.name}: dossier number {dossier} or NUMAC {doc.sid} is in the directory two times")
        docs[doc.sid], cites[doc.sid] = doc, notes
        if dossier:
            by_dossier[dossier] = doc.sid
        tokens += n

    if not any(d.nodes for d in docs.values()):
        raise LegalizeError(f"{md_dir}: no article in any file; the file format is not the expected one")
    labels = {}
    for sid, doc in docs.items():
        labels[sid] = {}
        for node in doc.nodes:
            labels[sid].setdefault(node.label, node.sid)

    rels = []
    for sid in sorted(docs):
        for kind, cited, nr in cites[sid]:
            target = by_dossier.get(cited) or dossier_code(cited)
            rels.append(ArtRelation(rid=len(rels) + 1, host=sid, host_ver=0, rtype=kind_id(kind), rtype_name=kind,
                                    target=target, art=labels.get(target, {}).get(nr, 0), ver=0, nr=nr))
    index = tuple(sorted(set(docs) | {r.target for r in rels}))
    return Snapshot(SOURCE, snapshot_date, index, tuple(docs[s] for s in sorted(docs)), (),
                    tuple(rels), sum(1 for r in rels if r.target not in docs), source_art_rels=tokens,
                    source_without_article=tokens - len(rels))


def plain_labels(text: str) -> set:
    """The labels of the lines that start with `Article` but are no heading. Some are articles
    that the copy did not mark; some are quoted text of an amendment. The reader does not use them."""
    return {norm_label(x) for x in PLAIN.findall(text)}


def cited_plain_lines(snap: Snapshot, md_dir: Path) -> int:
    """The number of citations into an act of the copy whose article is missing, but whose label
    is on a plain `Article` line of that act. These entries of `art_faults` can come from the copy."""
    misses = [r for r in snap.art_rels if r.art == 0 and r.nr and r.target < 10_000_000_000]
    with_data = {d.sid for d in snap.documents if d.source == SOURCE}
    plain = {sid: plain_labels((Path(md_dir) / f"{sid}.md").read_text(encoding="utf-8"))
             for sid in {r.target for r in misses} if sid in with_data}
    return sum(1 for r in misses if r.nr in plain.get(r.target, ()))


def repeated_labels(snap: Snapshot) -> int:
    """The number of article headings whose label occurs earlier in the same act."""
    return sum(len(d.nodes) - len({n.label for n in d.nodes}) for d in snap.documents)


def copy_commit(copy: Path):
    """(commit, commit date) of the clone at `copy`, or None. A directory inside another
    repository is not a clone: Git would report the commit of that other repository."""
    def git(*args):
        return subprocess.run(["git", "-C", str(copy), *args], capture_output=True, text=True).stdout.strip()
    top = git("rev-parse", "--show-toplevel")
    if not top or Path(top).resolve() != Path(copy).resolve():
        return None
    return git("rev-parse", "HEAD"), git("log", "-1", "--format=%cs")


def verified_article_ranges(relations, documents):
    candidates = [(relation, match) for relation in relations if not relation.art
                  and (match := re.fullmatch(r"([1-9][0-9]*)-([1-9][0-9]*)", relation.nr))]
    targets = {relation.target for relation, _ in candidates}
    by_id = {document.sid: document.nodes for document in documents if document.sid in targets}
    ranges = []
    for relation, match in candidates:
        nodes = by_id.get(relation.target, ())
        first, last = map(int, match.groups())
        if first >= last or last - first >= len(nodes):
            continue
        labels = [str(number) for number in range(first, last + 1)]
        members = {}
        for node in nodes:
            if node.kind != "article" or not (prefix := re.match(r"[0-9]+", node.label)):
                continue
            if first <= int(prefix[0]) <= last:
                if node.label not in labels or node.label in members:
                    break
                members[node.label] = node
        else:
            if set(members) == set(labels):
                ranges.append((relation, tuple(members[label] for label in labels)))
    return ranges


def main(argv=None) -> int:
    from tools import generate
    from tools.sources import refli
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="cache/legalize-be/be")
    ap.add_argument("--date", help="the snapshot date, YYYY-MM-DD; default: the date of the commit of the copy")
    ap.add_argument("--out", default=".")
    ap.add_argument("--refli", type=Path, help="frozen Refli catalog with verified dossier evidence")
    ap.add_argument("--dossier-corrections", type=Path, default=refli.DOSSIER_CORRECTIONS,
                    help="reviewed citation corrections to use with the catalog")
    ap.add_argument("--article-evidence", type=Path, default=refli.ARTICLE_EVIDENCE,
                    help="verified cross-source article headings to use with the catalog")
    ap.add_argument("--results", default="results/justel")
    a = ap.parse_args(argv)
    found = copy_commit(Path(a.dir).parent)
    if not found:
        print(f"error: {Path(a.dir).parent} is not the top of a Git clone; the commit of the copy is unknown",
              file=sys.stderr)
        return 1
    commit, commit_date = found
    try:
        snap = load(Path(a.dir), a.date or commit_date)
    except LegalizeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    base = snap
    corrections = {}
    ranges = []
    if a.refli:
        catalog = refli.read_catalog(a.refli)
        notices = ()
        if a.dossier_corrections.is_file():
            corrections, notices = refli.read_corrections(a.dossier_corrections)
        articles = refli.read_article_evidence(a.article_evidence) if a.article_evidence.is_file() else {}
        snap = refli.attach_evidence(base, catalog.entries + notices, corrections, article_evidence=articles)
    data_ids = {doc.sid for doc in snap.documents}
    missing = Counter((r.target, r.rtype_name) for r in snap.art_rels if r.target not in data_ids)
    coverage = {
        "source_copy_documents": len(base.documents),
        "refli_documents": len(snap.documents) - len(base.documents),
        "refli_restored_relations": base.not_fetched - snap.not_fetched,
        "unresolved_cited_dossiers": len({dossier for dossier, _ in missing}),
    }
    if a.refli:
        recovered = [(before, after) for before, after in zip(base.art_rels, snap.art_rels)
                     if before.target != after.target]
        provision_kinds = {(doc.sid, node.sid): node.kind for doc in snap.documents for node in doc.nodes
                           if node.kind in ("disposition", "notice")}
        matches = Counter(provision_kinds.get((r.target, r.art), "article") for _, r in recovered if r.art)
        ranges = verified_article_ranges((after for _, after in recovered), snap.documents)
        resolved_ranges = {relation.rid: members for relation, members in ranges}
        coverage.update({
            "refli_snapshot_date": catalog.date,
            "reviewed_correction_relations": sum(
                refli.corrected_citation_target(corrections, before) == after.target
                for before, after in recovered),
            "refli_restored_article_matches": matches["article"],
            "refli_restored_disposition_matches": matches["disposition"],
            "refli_restored_notice_matches": matches["notice"],
            "refli_restored_article_ranges": len(ranges),
            "refli_unmatched_article_relations": sum(not r.art and r.rid not in resolved_ranges for _, r in recovered),
            "refli_restored_relations_by_cited_kind": dict(sorted(Counter(r.rtype_name for _, r in recovered).items())),
        })
    counts = generate.write_all(snap, Path(a.out), Path(a.results), article_ranges=ranges,
                                extra={"source_copy": "legalize-be", "source_commit": commit,
                                       "repeated_labels": repeated_labels(snap),
                                       "cited_plain_lines": cited_plain_lines(snap, Path(a.dir)),
                                       **coverage})
    generate.write_unresolved_dossiers(Path(a.results), [
        (dossier_label(dossier), kind, total) for (dossier, kind), total in
        sorted(missing.items(), key=lambda item: (-item[1], item[0]))
    ])
    if a.refli:
        generate.write_unmatched_articles(Path(a.results), [
            (after.rid, after.host, dossier_label(before.target), after.rtype_name, after.target, after.nr)
            for before, after in recovered if not after.art and after.rid not in resolved_ranges
        ])
        generate.write_article_range_results(Path(a.results), [
            (after.rid, after.host, dossier_label(before.target), after.rtype_name, after.target, after.nr,
             " ".join(node.label for node in resolved_ranges[after.rid]))
            for before, after in recovered if after.rid in resolved_ranges
        ])
    print({k: v for k, v in counts.items() if k != "relation_types"}, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
