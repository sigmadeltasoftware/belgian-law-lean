# Reproduce the results

## What you need

- Python 3.11 or later. No package from outside the standard library.
- [`elan`](https://github.com/leanprover/elan). It installs the Lean version that `lean-toolchain` names.
- Network access to `https://codex.opendata.api.vlaanderen.be`.

## The slice

```sh
tools/run-all.sh
```

The script does these steps and stops at the first failure:

1. `python3 -m tools.generate` downloads each missing reply to `cache/`, then writes `BeLaw/Codex/`,
   `BeLaw.lean`, and `results/codex/`.
2. `python3 -m tools.check_lean_source` rejects `native_decide`, `sorry`, `axiom`, and foreign imports.
3. `lake build` lets the Lean kernel check each theorem.
4. `python3 -m tools.check_counts` compares the Lean text with `results/codex/counts.json`.
5. `python3 -m tools.render_readme` writes `README.md` from `tools/README.template.md`.

The download is polite: one request for each second, and no second request for a cached URL.
If the download stops, start the script again. It continues from the cache.

The Codex changes each day. A new run on a later day gives a later snapshot date and can give
other numbers. To repeat the committed numbers exactly, you need the cache of that day.

## Saved Justel pages

This project does not download from the Justel site. The site disallows that in `robots.txt`.
The committed Justel results come from the `legalize-be` copy (see the end of this file).

The adapter `tools/sources/justel.py` can also read Dutch Justel pages that a person saved by
hand to `justel-html/`, one `.html` file for each act. The script uses them only if
`cache/legalize-be/be` does not exist:

```sh
JUSTEL_DATE=2026-12-10 tools/run-all.sh
```

`JUSTEL_DATE` is the day you saved the pages. Without the copy and without `justel-html/`, the
script keeps the committed Justel results.

## The tests

```sh
python3 -m unittest discover -s tests -t .
```

No test calls the network. Some tests run `lake build` on a small package in a temporary directory.

## A new slice

```sh
python3 -m tools.make_slice --seed 1018092 --limit 200 --budget 2400 --out slice/codex-slice.json
```

- `--seed`: the document id where the walk starts.
- `--limit`: the number of documents.
- `--budget`: the maximum number of requests for article-hosted relations. Each article version
  in force costs two requests.

## The full Codex

Before you publish the result of the full run, check these points:

1. The licence of the Codex open data must permit the release of the generated data.
2. The download makes about three requests for each document, and two more for each article
   version in force. The measured numbers of the slice are in the design document:
   `docs/recurse/specs/2026-12-10-belgian-law-lean-design.md`.

To start the full run, write the full slice file, then run the pipeline on it:

```sh
python3 -m tools.make_slice --all --out cache/codex-full.json
tools/run-all.sh cache/codex-full.json
```

The full slice holds every indexed document. Its `deep` list is the one of the committed slice.
If the run stops, start it again: the cache keeps each reply, so no request is made twice.

## Justel (all primary legislation)

The Justel data comes from the `legalize-be` copy. Clone it into the cache, then run the pipeline:

```sh
git clone --depth 1 https://github.com/legalize-dev/legalize-be.git cache/legalize-be
tools/run-all.sh
```

The pipeline reads `cache/legalize-be/be`. The snapshot date is the date of the commit of the copy.
`results/justel/counts.json` records that commit in `source_commit`.

## Gallilex (French Community)

The Gallilex download takes about 77 hours: about 27,800 pages at one request for each
10 seconds, as the `robots.txt` of the site asks. Start it, and start it again if it stops:

```sh
python3 -m tools.sources.gallilex --download --cache cache/gallilex
```

The cache keeps each page. `tools/run-all.sh` then writes the Lean data from the cache only.
The snapshot date is the first day of the download, in `cache/gallilex/snapshot-date`.

## Supplemental legislation from Lex Iterata

The committed input, `data/refli.json.gz`, is an offline snapshot of the French annual indexes
and the [Lex Iterata Markdown archive](https://github.com/hypered/iterata-md). The snapshot
preserves the publication identifier, act date, category, dossier when verified and article
headings when supplied. Archive records must agree with their official ELI or Gazette publication
link. Reviewed dossier corrections are in `data/justel-dossier-corrections.json`.
This file also holds identifiers and article headings verified in individual Justel browser lookups
for publications outside the archive.
The Justel generator writes a report of unresolved dossier-and-kind pairs.

To regenerate the two affected Lean namespaces using the committed primary copy and supplement:

```sh
python3 -m tools.sources.legalize --refli data/refli.json.gz
python3 -m tools.sources.refli
python3 -m tools.check_counts justel .
python3 -m tools.check_counts refli .
python3 -m tools.render_readme .
```

The catalog generator uses the existing primary Justel and Codex declarations for exact
NUMAC matching. To refresh the offline input from saved pages, name annual indexes
`index/<category>-<year>.html` and detail pages `detail/<identifier>.html` below a cache directory.
The source URLs are `https://refli.be/fr/lex/<category>/<year>` and
`https://refli.be/fr/lex/<identifier>`. Then run:

```sh
python3 -m tools.sources.refli --freeze cache/refli --date YYYY-MM-DD
```

To merge the pinned bulk archive into the catalog, download the source tarball and run:

```sh
refli_revision=8434c001db572cf1ff22a6919ce15bb868c8853c
curl -fL "https://codeload.github.com/hypered/iterata-md/tar.gz/$refli_revision" -o cache/iterata.tar.gz
python3 -m tools.sources.refli --archive cache/iterata.tar.gz \
  --archive-commit "$refli_revision" --date 2026-12-14
```

The archive is read as a stream. The recorded SHA-256 appears in `results/refli/counts.json`
and in the frozen snapshot.

## Local search index

The search index reads source files and caches without changing the Lean corpus.
Use the pinned Iterata archive described above, the Justel Markdown clone and the
Codex and Gallilex caches. The optional court catalogs are the Constitutional
Court's recent public judgment metadata. Download each annual list once per
language and keep it in the local cache.

```sh
for lang in fr nl; do
  for year in 2025 2026; do
    curl -fsSL "https://${lang}.const-court.be/api/v2/juris/judgments?lang=$lang&flat=1&year=$year" \
      -o "cache/search-court-$lang-$year.json"
  done
done

python3 -m tools.search build \
  --archive cache/iterata.tar.gz \
  --justel-dir cache/legalize-be/be --codex-cache cache --gallilex-cache cache/gallilex \
  --court-catalog cache/search-court-fr-2025.json --court-catalog cache/search-court-nl-2025.json \
  --court-catalog cache/search-court-fr-2026.json --court-catalog cache/search-court-nl-2026.json
```

The SQLite index supports exact identifiers and BM25 keyword search immediately.
For hybrid topic search, use a Python environment that supports ONNX Runtime,
download the checksum-pinned multilingual E5 model, and build vectors once.

```sh
uv venv --python 3.13 cache/search-venv
uv pip install --python cache/search-venv/bin/python -r tools/requirements-search.txt
cache/search-venv/bin/python -m tools.search model
cache/search-venv/bin/python -m tools.search embed
cache/search-venv/bin/python -m tools.search status
cache/search-venv/bin/python -m tools.search query "energy contract cancellation" --limit 5
cache/search-venv/bin/python -m tools.search query "ECLI:BE:GHCC:2025:ARR.031" --kind Ruling
```

Search uses available Markdown body text from Justel and Lex Iterata, Codex
titles and headings, Gallilex titles, and Constitutional Court descriptions,
keywords and available dispositions. The Court results link to the judgment
and its PDF. This is coverage of the selected Court catalogs and the rulings
found in the Gazette archive. Keyword search covers the indexed text, while
embedding search ranks titles and court keywords across languages. Use
`--source`, `--language` or `--kind Ruling` to narrow results.
`--mode keyword` and `--mode semantic` select one ranking method.
Rebuild the vectors after replacing the SQLite index.
