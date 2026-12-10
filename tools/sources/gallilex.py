"""Adapter for Gallilex, the legislation of the French Community (Fédération Wallonie-Bruxelles).

Gallilex lists each document in its sitemap. Each normative text has one page with its date, its
title and its typed relations to other Gallilex documents ("Modifie", "Est abrogé par", …).
The text itself is a PDF; this project does not read it. The site asks for 10 seconds between
requests in `robots.txt`, and the download obeys that.

Usage: python3 -m tools.sources.gallilex --download --cache cache/gallilex
"""
import argparse
import re
import sys
from pathlib import Path

BASE = "https://gallilex.cfwb.be"
SOURCE = "gallilex"
KIND = "textes-normatifs"
INTERVAL = 10.0   # the Crawl-delay of the site

LOC = re.compile(r"<loc>([^<]*)</loc>")
DOC_PATH = re.compile(re.escape(BASE) + r"/([a-z-]+)/(\d+)$")


class GallilexError(Exception):
    """A Gallilex reply does not have the expected content."""


def act_url(sid: int) -> str:
    return f"{BASE}/{KIND}/{sid}"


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


def main(argv=None) -> int:
    from tools.fetch import Fetcher, FetchError
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true", help="download the sitemap and each normative text")
    ap.add_argument("--cache", default="cache/gallilex")
    a = ap.parse_args(argv)
    f = Fetcher(Path(a.cache), min_interval=INTERVAL)
    ids = sitemap_ids(f)
    acts = ids[KIND]
    failed = []
    for n, sid in enumerate(acts):
        if n % 500 == 0:
            print(f"{n}/{len(acts)} texts, {f.requests_made} requests", file=sys.stderr, flush=True)
        try:
            f.get_text(act_url(sid))
        except FetchError as e:
            failed.append(sid)
            print(f"error: {e}", file=sys.stderr, flush=True)
    print(f"done: {len(acts) - len(failed)} of {len(acts)} texts, {len(failed)} failed", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
