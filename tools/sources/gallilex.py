"""Adapter for Gallilex, the legislation of the French Community (Fédération Wallonie-Bruxelles).

Gallilex lists each document in its sitemap. Each normative text has one page with its date, its
title and its typed relations to other Gallilex documents ("Modifie", "Est abrogé par", …).
The text itself is a PDF; this project does not read it. The site asks for 10 seconds between
requests in `robots.txt`, and the download obeys that.

Usage: python3 -m tools.sources.gallilex --download --cache cache/gallilex
"""
import argparse
import html as htmllib
import re
import sys
from pathlib import Path

from tools.records import DocRelation, Document, Snapshot

BASE = "https://gallilex.cfwb.be"
SOURCE = "gallilex"
KIND = "textes-normatifs"
INTERVAL = 10.0   # the Crawl-delay of the site

# The relation fields of a page; the position gives the type id.
RELATIONS = ("Modifie", "Est modifié par", "Abroge", "Est abrogé par", "Textes de référence",
             "Est référencé par", "Textes dépendants", "Textes connexes",
             "Est indiqué comme texte connexe par")
HEADER = re.compile(r'<h1 class="node-title"><time datetime="(\d{4}-\d{2}-\d{2})[^"]*">[^<]*</time>(.*?)</h1>', re.S)
NUMBER = re.compile(r"Document n° (\d+)")
FIELD = re.compile(r'<div class="col-lg-3 col-md-4 node-data-label">([^<]*)</div>')
ROW = re.compile(r'class="views-row"')
LINK = re.compile(r'href="/(textes-normatifs|circulaires|actes-de-delegation)/(\d+)"')   # the first one in a row
LOC = re.compile(r"<loc>([^<]*)</loc>")
DOC_PATH = re.compile(re.escape(BASE) + r"/([a-z-]+)/(\d+)$")


class GallilexError(Exception):
    """A Gallilex reply does not have the expected content."""


def act_url(sid: int) -> str:
    return f"{BASE}/{KIND}/{sid}"


def _plain(fragment: str) -> str:
    return " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def parse_act(page: str, sid: int):
    """The document of one page, its relations as (field label, target id), and the number of
    rows in its relation fields. That number comes from a pattern apart from the link pattern."""
    header, number = HEADER.search(page), NUMBER.search(page)
    if not header or not number:
        raise GallilexError(f"{sid}: not a Gallilex text page")
    if int(number.group(1)) != sid:
        raise GallilexError(f"{sid}: the page states document number {number.group(1)}")
    parts = FIELD.split(page)
    fields, rels, rows = {}, [], 0
    for i in range(1, len(parts) - 1, 2):   # in page order
        label, body = parts[i].strip(), parts[i + 1]
        if label in fields:
            raise GallilexError(f"{sid}: the field {label!r} is on the page two times")
        fields[label] = body
        if label in RELATIONS:
            rows += len(ROW.findall(body))
            before = len(rels)
            for row in ROW.split(body)[1:]:
                link = LINK.search(row)
                if link:
                    rels.append((label, int(link.group(2))))
            if len(LINK.findall(body)) != len(rels) - before:   # a second count, apart from the row pattern
                raise GallilexError(f"{sid}: the field {label!r} has {len(LINK.findall(body))} links "
                                    f"and {len(rels) - before} relations")
    doc = Document(source=SOURCE, sid=sid, numac=0, type=_plain(fields.get("Nature juridique", "")),
                   title="", date=header.group(1), federal=_plain(fields.get("Niveau de pouvoir", "")) == "Fédéral",
                   has_content=False, in_force=not ROW.search(fields.get("Est abrogé par", "")), nodes=())
    return doc, rels, rows


def empty_rows(page: str) -> int:
    """The rows of the relation fields that have no text and no link."""
    parts = FIELD.split(page)
    return sum(1 for i in range(1, len(parts) - 1, 2) if parts[i].strip() in RELATIONS
               for row in ROW.split(parts[i + 1])[1:] if not LINK.search(row) and not _row_text(row))


def _row_text(segment: str) -> str:
    """The text of one row segment. It starts after the row attribute and can end in an open tag."""
    html = re.sub(r"<[^>]*$", "", segment.split(">", 1)[-1])
    return _plain(re.sub(r"<b>[^<]*</b>\s*:", " ", html))   # a bold label without its value is no text


def load(f, ids: dict, snapshot_date: str) -> Snapshot:
    """The snapshot of the downloaded normative texts. `ids` is the result of `sitemap_ids`.
    A text that is not in the cache is in the index, without data."""
    from tools.fetch import FetchError
    docs, rels, rows, empty = [], [], 0, 0
    for sid in ids[KIND]:
        try:
            page = f.get_text(act_url(sid))
        except FetchError:
            continue
        doc, links, n = parse_act(page, sid)
        docs.append(doc)
        rows += n
        empty += empty_rows(page)
        for label, target in links:
            rels.append(DocRelation(rid=len(rels) + 1, host=sid, host_ver=0, rtype=RELATIONS.index(label) + 1,
                                    rtype_name=label, target=target))
    index = tuple(sorted(x for v in ids.values() for x in v))
    return Snapshot(SOURCE, snapshot_date, index, tuple(docs), tuple(rels), (), 0, source_doc_rels=rows,
                    empty_rows=empty)


def not_downloaded(snap: Snapshot, ids: dict) -> int:
    return len(ids[KIND]) - len(snap.documents)


def sitemap_ids(f) -> dict:
    """The ids of each kind of document in the sitemap, sorted. An id is unique over all kinds."""
    pages = LOC.findall(f.get_text(f"{BASE}/sitemap.xml"))
    ids, seen = {}, set()
    for page in pages:
        for loc in LOC.findall(f.get_text(page)):
            m = DOC_PATH.match(loc)
            if not m:
                continue
            kind, sid = m.group(1), int(m.group(2))
            if sid in seen:
                raise GallilexError(f"id {sid} is in the sitemap two times")
            seen.add(sid)
            ids.setdefault(kind, []).append(sid)
    if not ids.get(KIND):
        raise GallilexError(f"the sitemap lists no {KIND}")
    return {kind: sorted(v) for kind, v in ids.items()}


def snapshot_date(cache_dir: Path, today: str = None) -> str:
    """The first day of the download. The download writes it; the generation reads it."""
    path = Path(cache_dir) / "snapshot-date"
    if path.exists():
        return path.read_text().strip()
    if today is None:
        raise GallilexError(f"{path}: no snapshot date; run the download first")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(today + "\n")
    return today


def _offline(request, timeout=None):
    from tools.fetch import FetchError
    raise FetchError(f"{request.full_url}: not in the cache")


def offline_fetcher(cache_dir: Path):
    """A fetcher that reads the cache only: a page that is not there raises at once, with no wait."""
    from tools.fetch import Fetcher
    return Fetcher(Path(cache_dir), min_interval=0.0, opener=_offline)


def download(f, acts: list) -> list:
    """Download each text page. A page that is not a text page (for example a bot challenge
    with status 200) leaves the cache, so a later attempt asks for it again. Returns the
    ids that failed."""
    from tools.fetch import FetchError, text_path
    failed = []
    for n, sid in enumerate(acts):
        if n % 500 == 0:
            print(f"{n}/{len(acts)} texts, {f.requests_made} requests", file=sys.stderr, flush=True)
        try:
            parse_act(f.get_text(act_url(sid)), sid)
        except (FetchError, GallilexError) as e:
            text_path(f.cache_dir, act_url(sid)).unlink(missing_ok=True)
            failed.append(sid)
            print(f"error: {e}", file=sys.stderr, flush=True)
    return failed


def main(argv=None) -> int:
    import datetime
    from tools.fetch import Fetcher
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true", help="download the sitemap and each normative text")
    ap.add_argument("--generate", action="store_true", help="write the Lean data from the cache only")
    ap.add_argument("--cache", default="cache/gallilex")
    ap.add_argument("--out", default=".")
    ap.add_argument("--results", default="results/gallilex")
    a = ap.parse_args(argv)
    if a.generate:
        from tools import generate
        f = offline_fetcher(Path(a.cache))
        ids = sitemap_ids(f)
        snap = load(f, ids, snapshot_date(Path(a.cache)))
        counts = generate.write_all(snap, Path(a.out), Path(a.results),
                                    extra={"texts_not_downloaded": not_downloaded(snap, ids),
                                           "documents_by_kind": {k: len(v) for k, v in ids.items()}})
        print({k: v for k, v in counts.items() if k != "relation_types"}, file=sys.stderr)
        return 0
    snapshot_date(Path(a.cache), datetime.date.today().isoformat())
    f = Fetcher(Path(a.cache), min_interval=INTERVAL)
    ids = sitemap_ids(f)
    acts = ids[KIND]
    failed = download(f, acts)
    print(f"done: {len(acts) - len(failed)} of {len(acts)} texts, {len(failed)} failed", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
