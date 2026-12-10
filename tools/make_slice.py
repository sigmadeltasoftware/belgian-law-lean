"""Select the documents of the slice.

The slice is a breadth-first walk over the document relations from a seed document. Only
targets with content enter the slice. `deep` is the longest prefix of the slice whose article
versions in force fit in the request budget; only those get the article-hosted relations.

Usage: python3 -m tools.make_slice --seed 1018092 --limit 200 --budget 2400 --out slice/codex-slice.json

The full Codex: `--all` writes every indexed document, and keeps the `deep` list of `--base`.
       python3 -m tools.make_slice --all --base slice/codex-slice.json --out cache/codex-full.json
"""
import argparse
import json
import sys
from pathlib import Path

from tools.fetch import Fetcher
from tools.sources import codex


def walk(f, seed: int, limit: int) -> list:
    docs, seen, level = [seed], {seed}, [seed]
    while level and len(docs) < limit:
        following = []
        for sid in level:
            if len(docs) >= limit:
                break
            items = codex._pages(f, f"{codex.BASE}/WetgevingDocument/{sid}/DocumentRelaties")
            for target in sorted({x["WetgevingDocumentId"] for x in items if x.get("HeeftInhoud")}):
                if target not in seen and len(docs) < limit:
                    seen.add(target)
                    docs.append(target)
                    following.append(target)
        level = following
    return docs


def deep_prefix(live_counts: list, budget: int) -> list:
    """`live_counts` is [(document id, versions in force)]. Each version costs two requests."""
    deep, used = [], 0
    for sid, live in live_counts:
        used += 2 * live
        if used > budget:
            break
        deep.append(sid)
    return deep


def full_slice(index_ids: list, base: dict) -> dict:
    """Every indexed document. `deep` is the part of the `deep` list of `base` that is indexed."""
    ids = sorted(index_ids)
    indexed = set(ids)
    return {"source": "codex", "seed": base.get("seed"), "docs": ids,
            "deep": [d for d in base["deep"] if d in indexed]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1018092)
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--budget", type=int, default=2400)
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--out", default="slice/codex-slice.json")
    ap.add_argument("--all", action="store_true", help="every indexed document")
    ap.add_argument("--base", default="slice/codex-slice.json", help="with --all: the deep list to keep")
    a = ap.parse_args(argv)
    f = Fetcher(Path(a.cache))
    if a.all:
        s = full_slice([x["Id"] for x in codex.list_ids(f)], json.loads(Path(a.base).read_text()))
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(s) + "\n")
        print(f"full slice: {len(s['docs'])} documents, {len(s['deep'])} deep", file=sys.stderr)
        return 0
    docs = walk(f, a.seed, a.limit)
    date = f.get_json(f"{codex.BASE}/WetgevingDocument/BijgewerktTot")[:10]
    counts = []
    for sid in docs:
        doc = codex.parse_document(f.get_json(f"{codex.BASE}/WetgevingDocument/{sid}/VolledigDocument"), date)
        counts.append((sid, sum(1 for n in doc.nodes if n.cur)))
    deep = deep_prefix(counts, a.budget)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"source": "codex", "seed": a.seed, "docs": docs, "deep": deep}, indent=1) + "\n")
    print(f"slice: {len(docs)} documents, {len(deep)} deep, {f.requests_made} requests", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
