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
    # Original VAT Code, printed page 7069, under the repeal provisions.
    "1969070305": ("https://www.ejustice.just.fgov.be/mopdf/1969/07/17_1.pdf#page=25",
                   "f0299af855e2c33d6190511132abed9d7a0b431198ea81fd1ff1062fcf7fa70f", ("94",)),
    # The higher-education organization law starts at printed page 3037.
    "1977021802": ("https://www.ejustice.just.fgov.be/mopdf/1977/03/12_1.pdf#page=7",
                   "70db155c9addaebd3cea4342056488bbc38b4cf23623ae02d4dea35aea088540",
                   ("10", "11", "12", "13")),
    # The farm-tenancy law starts at printed page 16847. The French and
    # Dutch columns confirm the cited headings through Article 44.
    "1988016201": ("https://www.ejustice.just.fgov.be/mopdf/1988/12/06_1.pdf#page=3",
                   "85718c414e1d8ac0f38b89bcebcf82de76e107533d27f9bc5034186a23a64054",
                   tuple(str(i) for i in range(1, 45))),
    # The fiscal provisions law starts at printed page 21141. The two
    # columns contain the following cited headings.
    "1989004221": ("https://www.ejustice.just.fgov.be/mopdf/1989/12/29_1.pdf#page=3",
                   "0325e1541e58076fddbfdc4072cce50c630058bcfaf0085071ea5311ca01f7bc",
                   tuple("70 72 73 75 76 77 78 82 83 84 85 86 91 92 93 94 95 96 99 100 101 102 103 104 "
                         "106 109 228 231 232 233 234 235 236 237 238 240 303 311".split())),
    # The consumer protection amendment starts at printed page 17998.
    "1989022228": ("https://www.ejustice.just.fgov.be/mopdf/1989/10/26_1.pdf#page=4",
                   "440d39f490c3bb6750dcea91ebf82ad9dff8dd12a17c68083441b147c3c6e46d",
                   tuple("1 2 3 4 5 6 8 9 10 13 14 15 16 17 18".split())),
    # Election of the German-speaking Community Council, printed pages 14328–14355.
    "1990000342": ("https://www.ejustice.just.fgov.be/mopdf/1990/07/20_1.pdf#page=28",
                   "94345ffdb6a821e2fe44a63faa1443ab9a2e9173a6ff09074a63a298be2fd895", ("51", "52")),
    # The road-traffic law runs from printed page 21184 to its signature
    # in the 8 November 1990 issue.
    "1990014221": ("https://www.ejustice.just.fgov.be/mopdf/1990/11/08_1.pdf#page=4",
                   "3b19ddc9ba5a138eafee3c8dacce61db8f6024bd99e635be1bf58e562c1062c9",
                   tuple("1 2 3 4 5 6 7 8 9 10 11 12 13 14 16 17 18 22 23 24 25 26 27 28 29 30 31 32 "
                         "34 35 36 37 38".split())),
    # The company-law act starts at printed page 16516 and ends after
    # Article 56. Both columns were checked against the cited headings.
    "1991009960": ("https://www.ejustice.just.fgov.be/mopdf/1991/07/26_1.pdf#page=28",
                   "e3b54b3d1556d9bcf56e0e8a137ea35e47770069bd4a2c30418fb1c955bf11e7",
                   tuple("1 2 3 4 5 6 8 10 11 12 15 16 18 19 20 21 22 24 25 27 28 29 30 31 32 33 "
                         "34 35 36 37 38 39 40 41 42 43 45 46 47 49 51 54".split())),
    # Two distinct Walloon waste amendments, at printed pages 20408 and 25916.
    "1991027418": ("https://www.ejustice.just.fgov.be/mopdf/1991/09/18_1.pdf#page=52",
                   "9035bb4b529a7379ce5d02d9e1534f14ec6560181227395387825845ef839eaa",
                   (*map(str, range(1, 25)), "24bis", *map(str, range(25, 30)))),
    "1991027530": ("https://www.ejustice.just.fgov.be/mopdf/1991/11/20_1.pdf#page=64",
                   "8327db146bb92c47c2bb1386d6e39a30b16aab4da21a22fb28c94f715378f887",
                   (*map(str, range(1, 18)), "17bis", "18", "19")),
    # The Judicial Code amendment starts at printed page 19066 and ends
    # at the signature of 3 August 1992. Both language columns were checked.
    "1992009825": ("https://www.ejustice.just.fgov.be/mopdf/1992/08/31_1.pdf#page=2",
                   "c014fb658de98d458129fb740cddace9bf3641c5e4f4c26d04a7f6b7c3167b66",
                   tuple("1 7 9 10 13 15 16 17 21 25 27 29 31 33 40 41 43 44 46 47 48 50 51 54 58".split())),
    # The child-labour law starts at printed page 18860. Its own headings
    # are distinct from the replacement provisions quoted under Article 1.
    "1992012719": ("https://www.ejustice.just.fgov.be/mopdf/1992/08/28_1.pdf#page=4",
                   "9db62e3d6f99f23abc1f795b3fb09ebbc5e3f299fac66754c4eac9caa7106fb8",
                   ("1", "5", "6", "7", "8")),
    # The original issue prints headings 1–18 on PDF pages 4–32. The Refli
    # publication record confirms the same date, title, and printed page 17176.
    "1993009679": ("https://www.ejustice.just.fgov.be/mopdf/1993/07/21_1.pdf#page=4",
                   "c6528b1b7c3b76e1de54c65d58529c18ea497178e420f543c39adfbd55760696",
                   tuple(str(i) for i in range(1, 19))),
    # Separate Brussels ordinances in the 26 November 1993 issue, at
    # printed pages 25407 and 25395 respectively.
    "1993031399": ("https://www.ejustice.just.fgov.be/mopdf/1993/11/26_1.pdf#page=21",
                   "d1474de88f9fefe66bd7bd2d936342a16da6421aebeb6e1f29d47465061e13a0",
                   tuple("3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 "
                         "31 32 33 34 35 37".split())),
    "1993031401": ("https://www.ejustice.just.fgov.be/mopdf/1993/11/26_1.pdf#page=9",
                   "d1474de88f9fefe66bd7bd2d936342a16da6421aebeb6e1f29d47465061e13a0",
                   tuple("7 8 9 13 15 16 17 18 21 25 27 28 29 30 31 32 33 34 35 36".split())),
    # Separate French originals in the 23 February 1994 issue.
    "1994027091": ("https://www.ejustice.just.fgov.be/mopdf/1994/02/23_1.pdf#page=24",
                   "313157bec086cd6d6abcfa920cf9672ec8a9c65c066e581cf8d45357127feebb",
                   tuple(str(i) for i in range(1, 19))),
    "1994027092": ("https://www.ejustice.just.fgov.be/mopdf/1994/02/23_1.pdf#page=30",
                   "313157bec086cd6d6abcfa920cf9672ec8a9c65c066e581cf8d45357127feebb",
                   tuple("1 2 3 4 5 6 8 10".split())),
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
