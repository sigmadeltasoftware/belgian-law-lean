"""Freeze article headings for unresolved Justel citations from local source copies."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from tools.fetch import Fetcher, cache_path
from tools.sources import codex, gallilex, legalize, refli

WALLEX = {
    "1988021111": "https://wallex.wallonie.be/contents/acts/6/6749/1.html?doc=3125",
    "1992025226": "https://wallex.wallonie.be/contents/acts/8/8317/1.html?doc=428",
    "2009203647": "https://wallex.wallonie.be/eli/arrete/2009/05/27/2009203647/2009/07/01",
}
REVIEWED_PUBLICATIONS = {
    # The original issue prints headings 1–18 on PDF pages 4–32. The Refli
    # publication record confirms the same date, title, and printed page 17176.
    "1993009679": ("https://www.ejustice.just.fgov.be/mopdf/1993/07/21_1.pdf#page=4",
                   "c6528b1b7c3b76e1de54c65d58529c18ea497178e420f543c39adfbd55760696",
                   tuple(str(i) for i in range(1, 19))),
    # Etaamb's transcription prints the publication identifier and the Article 69 heading.
    "2006202955": ("https://etaamb.openjustice.be/fr/arrete-du-gouvernement-de-la-communaute-francaise-du-2_n2006202955.html",
                   "c2f0b3007f82cc032425fafe05aceb6d43c4db40b53c22836934602c8547cf8f", ("69",)),
}


def wallex_headings(identifier, page, reference):
    direct = re.search(rf'<meta property="og:url" content="https://wallex\.wallonie\.be/eli/[^"]+/{identifier}(?:/[^"]*)?"', page)
    if not direct:
        title = re.search(r'<div id="title"[^>]*>(.*?)</div>', page, re.S)
        locator = re.search(r"M\.B\. du (\d{2}/\d{2}/\d{4}), p\. (\d+)\b", page)
        actual = refli.folded(refli.plain(title[1])) if title else ""
        expected = refli.folded(reference.get("title", ""))
        actual = re.sub(r"^0(?=\d)|\.(?=\s+-)", "", actual)
        expected = re.sub(r"^0(?=\d)|\.(?=\s+-)", "", expected)
        if (reference.get("Numéro") != identifier or not locator
                or locator.groups() != (reference.get("Publication", "").replace("-", "/"), reference.get("Page"))
                or actual != expected):
            raise ValueError(f"{identifier}: Wallex does not confirm the Gazette locator and act title")
    headings = re.findall(r'<p class="article-title">(.*?)</p>', page, re.S)
    return tuple(legalize.norm_label(m[1]) for heading in headings
                 if (m := re.fullmatch(r"Art\.\s+([0-9][0-9A-Za-z./-]*\.?)", refli.plain(heading))))


def collect(source, catalog, corrections, refli_pages, codex_cache, wallex_pages):
    base = legalize.load(source, legalize.copy_commit(source.parent)[1])
    reviewed, notices = refli.read_corrections(corrections)
    entries = catalog.entries + notices
    recovered = refli.attach_evidence(base, entries, reviewed)
    by_id = {entry.sid: entry for entry in entries}
    pending = defaultdict(set)
    for before, after in zip(base.art_rels, recovered.art_rels):
        if before.target != after.target and not after.art and after.target in by_id:
            pending[by_id[after.target].identifier].add(after.nr)

    def evidence(identifier, url, raw, headings):
        articles = [label for label in dict.fromkeys(headings) if label in pending[identifier]]
        if articles:
            return {"identifier": identifier, "url": url, "sha256": sha256(raw).hexdigest(),
                    "articles": articles}

    for identifier in pending:
        for language in ("fr", "nl"):
            path = refli_pages / f"{identifier}-{language}.html"
            if not path.is_file():
                continue
            raw = path.read_bytes()
            headings = refli.detail_articles(identifier, raw.decode("utf-8"), language)
            if row := evidence(identifier, f"https://refli.be/{language}/lex/{identifier}", raw, headings):
                yield row

    for identifier, url in WALLEX.items():
        path = wallex_pages / f"{identifier}.html"
        if identifier in pending and path.is_file():
            raw = path.read_bytes()
            reference = (refli_pages / f"{identifier}-fr.html").read_text(encoding="utf-8")
            fields = {name: refli.plain(value) for name, value in refli.FIELD.findall(reference)}
            title = refli.DETAIL_TITLE.search(reference)
            fields["title"] = refli.plain(title[1]) if title else ""
            if row := evidence(identifier, url, raw, wallex_headings(identifier, raw.decode("utf-8"), fields)):
                yield row

    for identifier, (url, digest, headings) in REVIEWED_PUBLICATIONS.items():
        articles = [label for label in headings if label in pending.get(identifier, ())]
        if articles:
            yield {"identifier": identifier, "url": url, "sha256": digest, "articles": articles}

    fetcher = Fetcher(codex_cache, min_interval=0, opener=gallilex._offline)
    for entry in codex.list_ids(fetcher):
        sid = entry["Id"]
        url = f"{codex.BASE}/WetgevingDocument/{sid}/VolledigDocument"
        path = cache_path(codex_cache, url)
        if not path.is_file():
            continue
        raw = path.read_bytes()
        full = json.loads(raw)
        metadata = full["Document"]
        identifier = str(metadata.get("Numac") or "")
        if identifier in pending and metadata["Id"] == sid:
            document = codex.parse_document(full, base.date)
            headings = (legalize.norm_label(node.label) for node in document.nodes if node.kind == "article")
            if row := evidence(identifier, url, raw, headings):
                yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--justel-dir", type=Path, default=Path("cache/legalize-be/be"))
    parser.add_argument("--catalog", type=Path, default=refli.SNAPSHOT)
    parser.add_argument("--dossier-corrections", type=Path, default=refli.DOSSIER_CORRECTIONS)
    parser.add_argument("--refli-pages", type=Path, default=Path("cache/evidence/articles"))
    parser.add_argument("--wallex-pages", type=Path, default=Path("cache/evidence/wallex"))
    parser.add_argument("--codex-cache", type=Path, default=Path("cache"))
    parser.add_argument("--out", type=Path, default=refli.ARTICLE_EVIDENCE)
    args = parser.parse_args()
    rows = sorted(collect(args.justel_dir, refli.read_catalog(args.catalog), args.dossier_corrections,
                          args.refli_pages, args.codex_cache, args.wallex_pages),
                  key=lambda row: (row["identifier"], row["url"]))
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(rows)} source records confirm headings in {len({row['identifier'] for row in rows})} publications")


if __name__ == "__main__":
    main()
