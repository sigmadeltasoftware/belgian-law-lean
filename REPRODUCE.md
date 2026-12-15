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
link. Reviewed `signed_date` and `signed_source` fields preserve the original Justel dossier and
supply the adoption date and citation link from the signed Gazette or a published erratum. The source checksums are recorded under
`results/coverage/search-inputs.sha256`. Reviewed dossier corrections are in
`data/justel-dossier-corrections.json`.
This file also holds identifiers and article headings verified in individual Justel browser lookups
for publications outside the archive.
The article evidence manifest records source URLs and checksums for reviewed
headings, repealed articles, judgment dispositions, and Gazette notices. Its aliases preserve
the connection between the original Justel label and the verified heading.
To refresh the article evidence manifest, save Etaamb transcriptions as
`cache/evidence/articles/<identifier>-etaamb.html` and run
`python3 -m tools.sources.article_evidence`. The importer checks the publication
number and reads consecutive headings between the enacting formula and signature.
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
refli_revision=3b8b810def0d8fcf1749e432af5d70b3146abb03
curl -fL "https://codeload.github.com/hypered/iterata-md/tar.gz/$refli_revision" -o cache/iterata.tar.gz
python3 -m tools.sources.refli --archive cache/iterata.tar.gz \
  --archive-commit "$refli_revision" --date 2026-12-14
```

The archive is read as a stream. The recorded SHA-256 appears in `results/refli/counts.json`
and in the frozen snapshot.

`data/pdg-gazette.json` supplies German Gazette titles and publication links
from the German-speaking Parliament’s weekly bulletins. A reviewed record
cites a same-day Gazette listing for the same act or includes the number
printed on the original German publication. Reviewed German article summaries
appear in search under their verified article headings. `python3 -m tools.sources.refli`
includes acts recovered from the printed originals. A search build and
`python3 -m tools.search append-publications` both include the German records.
Run `python3 -m tools.search embed` to extend the existing title vectors. The
[bulletin comparison](results/coverage/pdg-gazette-2026.csv) records the
German printed page, the corresponding French link where available and
any records whose publication number needs review.

## Wallex government order inventory

The public Wallex search can enumerate records classified as Walloon government
orders. The collector filters on legal order, issuing authority and act type,
and includes modifying texts. It subdivides capped date windows and uses each
uncapped response to build an inventory by Wallex record ID.

```sh
python3 -m tools.sources.wallex --from 2026-01-01 --through 2026-12-14 \
  --out results/coverage/wallex-orders-2026.csv
```

The report matches each Wallex ELI identifier and promulgation date against
the frozen Lex Iterata catalog. Legacy cards and unverified dates remain
in the report for review. Supply `--list-only` for record counts across a wider date range.
The collector caches successful requests so an interrupted run can resume
with the same arguments. Failed downloads are retried on rerun. Unexpected
listing markup stays in the comparison for review. [Wallex search](https://wallex.wallonie.be/home/recherche.html)

```sh
python3 -m tools.sources.wallex --through 2026-12-14 --list-only \
  --out cache/wallex-order-records-1980-2026.csv
gzip -n -c cache/wallex-order-records-1980-2026.csv \
  > results/coverage/wallex-order-records-1980-2026.csv.gz
python3 -m tools.sources.wallex --through 2026-12-14 \
  --out cache/wallex-identifiers-1980-2026.csv
gzip -n -c cache/wallex-identifiers-1980-2026.csv \
  > results/coverage/wallex-identifiers-1980-2026.csv.gz
```

The legacy comparison starts from cached listings, opens their Wallex pages
and matches the normalized title, promulgation date and printed Gazette
locator against the pinned archive. It records unresolved matches and the
checksum of each retrieved page. Fill the listing cache with the collector
before running the legacy comparison.

```sh
python3 -m tools.sources.wallex_legacy --archive cache/iterata.tar.gz --limit 2000 \
  --out results/coverage/wallex-legacy-first-2000.csv
python3 -m tools.sources.wallex_legacy --archive cache/iterata.tar.gz \
  --out cache/wallex-legacy-1980-2026.csv
gzip -n -c cache/wallex-legacy-1980-2026.csv \
  > results/coverage/wallex-legacy-1980-2026.csv.gz
python3 -m tools.sources.wallex_local --date 2026-12-14 \
  --legacy-audit results/coverage/wallex-legacy-1980-2026.csv.gz \
  --additional-audit results/coverage/wallex-disputed-numbers.csv.gz
```

The local Wallex generator keeps the official listing ID for each verified
card whose Gazette number remains unresolved. It verifies the cached listing
and version page, saves both checksums and generates `BeLaw.Wallex`.
The search build and `append-publications` load these records through the
same `--wallex-dir` option as the number-matched Wallex orders. Use
`--wallex-local-orders` to select a different local manifest.

After caching the search pages below, regenerate the historical Wallex headings
from versions that Wallex explicitly marks as no longer applicable. The Refli
Lean generator reads this manifest and preserves existing active headings.

```sh
python3 -m tools.sources.wallex_legacy --archive cache/iterata.tar.gz \
  --article-evidence data/wallex-article-evidence.json
python3 -m tools.sources.refli
```

## Local search index

The public [Etaamb publication calendar](https://etaamb.openjustice.be/fr/index.html)
supplies Gazette metadata for dated publication cards. The collector verifies
the number, publication date and per-type counts against each listing. These
commands reproduce the frozen comparison after the other sources have been
indexed.

```sh
python3 -m tools.sources.etaamb_catalog collect --from 1997-06-01 \
  --through 1998-05-31 --language fr --out cache/etaamb-1997-06_1998-05-fr.csv
python3 -m tools.sources.etaamb_catalog collect --from 2024-03-01 \
  --through 2024-03-31 --out cache/etaamb-2024-03.csv
python3 -m tools.sources.etaamb_catalog collect --from 2025-01-01 \
  --through 2026-11-23 --language fr --allow-incomplete --out cache/etaamb-2025-2026-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-1997-06_1998-05-fr.csv \
  cache/etaamb-2024-03.csv cache/etaamb-2025-2026-fr.csv \
  --db cache/search.sqlite --out cache/etaamb-base.csv.gz
cut -d, -f1 results/coverage/etaamb-wallex-issue-days.csv | tail -n +2 > cache/etaamb-wallex-dates.txt
python3 -m tools.sources.etaamb_catalog collect --dates-file cache/etaamb-wallex-dates.txt \
  --language fr --out cache/etaamb-wallex-issues.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-wallex-issues.csv \
  --previous cache/etaamb-base.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 1998-06-01 \
  --through 2000-09-30 --language fr --out cache/etaamb-1998-06_2000-09-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-1998-06_2000-09-fr.csv \
  --previous data/etaamb-orders.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 2000-10-01 \
  --through 2002-06-30 --language fr --out cache/etaamb-2000-10_2002-06-fr.csv
cut -d, -f1 results/coverage/etaamb-wallex-remaining-issues.csv | tail -n +2 > cache/etaamb-wallex-remaining.txt
python3 -m tools.sources.etaamb_catalog collect --dates-file cache/etaamb-wallex-remaining.txt \
  --language fr --out cache/etaamb-wallex-remaining.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-2000-10_2002-06-fr.csv \
  cache/etaamb-wallex-remaining.csv --previous data/etaamb-orders.csv.gz \
  --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 2002-07-01 \
  --through 2004-03-31 --language fr --out cache/etaamb-2002-07_2004-03-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-2002-07_2004-03-fr.csv \
  --previous data/etaamb-orders.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 2004-04-01 \
  --through 2007-02-28 --language fr --out cache/etaamb-2004-04_2007-02-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-2004-04_2007-02-fr.csv \
  --previous data/etaamb-orders.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 2007-03-01 \
  --through 2008-01-31 --language fr --out cache/etaamb-2007-03_2008-01-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-2007-03_2008-01-fr.csv \
  --previous data/etaamb-orders.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 2008-02-01 \
  --through 2009-01-31 --language fr --out cache/etaamb-2008-02_2009-01-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-2008-02_2009-01-fr.csv \
  --previous data/etaamb-orders.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 2009-02-01 \
  --through 2011-03-31 --language fr --out cache/etaamb-2009-02_2011-03-fr.csv
python3 -m tools.sources.etaamb_catalog collect --from 2018-01-01 \
  --through 2019-07-31 --language fr --out cache/etaamb-2018-01_2019-07-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-2009-02_2011-03-fr.csv \
  cache/etaamb-2018-01_2019-07-fr.csv \
  --previous data/etaamb-orders.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 2011-04-01 \
  --through 2012-05-31 --language fr --out cache/etaamb-2011-04_2012-05-fr.csv
python3 -m tools.sources.etaamb_catalog collect --from 2019-08-01 \
  --through 2020-09-30 --language fr --out cache/etaamb-2019-08_2020-09-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-2011-04_2012-05-fr.csv \
  cache/etaamb-2019-08_2020-09-fr.csv \
  --previous data/etaamb-orders.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 2012-06-01 \
  --through 2013-07-31 --language fr --out cache/etaamb-2012-06_2013-07-fr.csv
python3 -m tools.sources.etaamb_catalog collect --from 2020-10-01 \
  --through 2021-10-31 --language fr --out cache/etaamb-2020-10_2021-10-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-2012-06_2013-07-fr.csv \
  cache/etaamb-2020-10_2021-10-fr.csv \
  --previous data/etaamb-orders.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 2013-08-01 \
  --through 2014-06-30 --language fr --out cache/etaamb-2013-08_2014-06-fr.csv
python3 -m tools.sources.etaamb_catalog collect --from 2021-11-01 \
  --through 2022-08-31 --language fr --out cache/etaamb-2021-11_2022-08-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-2013-08_2014-06-fr.csv \
  cache/etaamb-2021-11_2022-08-fr.csv \
  --previous data/etaamb-orders.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 2014-07-01 \
  --through 2015-10-31 --language fr --out cache/etaamb-2014-07_2015-10-fr.csv
python3 -m tools.sources.etaamb_catalog collect --from 2022-09-01 \
  --through 2023-12-27 --language fr --out cache/etaamb-2022-09_2023-12-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-2014-07_2015-10-fr.csv \
  cache/etaamb-2022-09_2023-12-fr.csv \
  --previous data/etaamb-orders.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog collect --from 2015-11-01 \
  --through 2017-12-31 --language fr --out cache/etaamb-2015-11_2017-12-fr.csv
python3 -m tools.sources.etaamb_catalog collect --from 2023-12-28 \
  --through 2024-12-31 --language fr --out cache/etaamb-2023-12_2024-12-fr.csv
python3 -m tools.sources.etaamb_catalog compare cache/etaamb-2015-11_2017-12-fr.csv \
  cache/etaamb-2023-12_2024-12-fr.csv \
  --previous data/etaamb-orders.csv.gz --db cache/search.sqlite --out data/etaamb-orders.csv.gz
python3 -m tools.sources.etaamb_catalog generate data/etaamb-orders.csv.gz
```

The collector also writes a day audit with page checksums. The
`--allow-incomplete` option preserves verified cards when other calendar
dates cannot be verified. Search reads the frozen comparison in builds and
publication appends. The Lean namespace stores additional publications and
their verified headings when available.

The Refli Gazette comparison uses cached pages named `YYYY-MM-DD.html` in
`cache/evidence/refli-journal/`. The edition audit lists each page's source
URL and checksum. Run the comparison against the search index and official
publication manifest from before the Refli Gazette supplement was added.

```sh
cut -d, -f1 results/coverage/refli-journal-days.csv | tail -n +2 > cache/refli-journal-dates.txt
git show 3686059:data/official-publications.json > cache/official-publications-before-journal.json
python3 -m tools.sources.refli_journal --directory cache/evidence/refli-journal \
  --dates-file cache/refli-journal-dates.txt --previous cache/official-publications-before-journal.json \
  --supplements data/official-publications.json \
  --report results/coverage/refli-journal-comparison.csv.gz --days results/coverage/refli-journal-days.csv
python3 -m tools.sources.refli
```

For signed Gazette text, save the source URLs from
`data/etaamb-signed-texts.json` as `cache/evidence/etaamb-orders/<NUMAC>.html`.
Search checks the checksum, printed dates, title and article headings before
adding the text between the enacting clause and the signatures. Refresh an
existing search index with the following command. Pass the same
`--etaamb-text-dir` option to `build` or `append-publications` when creating
their rows.

```sh
python3 -m tools.search refresh-etaamb --etaamb-text-dir cache/evidence/etaamb-orders
```

The search index uses the pinned Iterata archive, the Justel Markdown clone and the
Codex and Gallilex caches. It also reads the verified official publications in
`data/official-publications.json`. For records confirmed by the Council of
State's Chrono catalogue, the manifest preserves the catalogue URL and page
checksum. These entries supply a title and Gazette link. Their article list
is empty until a text can be verified. The [November comparison](results/coverage/reflex-chrono-2026-11.csv)
records the exact Gazette identifiers and the disposition of each reviewed entry. The
11 December Gazette supplements record the source page and PDF checksum.
The search index reads their verified article text from the same manifest.
For signed historical acts without a verified NUMAC, it uses the refLex
identifier, such as `REFLEX9224`. These rows link to the original Gazette scan,
label the searchable text as an article summary and preserve checksums for both
the PDF and the catalogue record.

The manifest also includes signed orders published by Bruxelles Pouvoirs Locaux
with an unverified Gazette number. These entries use the stable catalogue node
as their exact search key, such as `BPL27890`. The index links to the signed
copy and shows reviewed article summaries. The [catalogue comparison](results/coverage/brussels-local-powers-orders.csv)
records the catalogue and Gazette links and identifies each signed addition.

The [Constitutional Court metadata API](https://fr.const-court.be/apis) supplies
annual judgment lists in French and Dutch. The indexed snapshot covers the
published catalog from 1985 through 14 December 2026. Cache each request and
space requests out.

```sh
for lang in fr nl; do
  for year in $(seq 1985 2026); do
    target="cache/search-court-$lang-$year.json"
    if [ ! -s "$target" ]; then
      curl -fsSL "https://${lang}.const-court.be/api/v2/juris/judgments?lang=$lang&flat=1&year=$year" \
        -o "$target"
      sleep 2
    fi
  done
done
```

Save Court of Cassation [TradCAS annual volumes](https://www.cass.be/Tradcas.html)
as `cache/evidence/courts/tradcas-YYYY.pdf`. Save [Libercas issues](https://www.cass.be/Libercas.html)
using names such as `lb-2024-01-fr.pdf` or `lb-2026-03-04-nl.pdf`.
The indexed snapshot used the TradCAS volumes from 2010 through 2026 and the
available French and Dutch Libercas issues for 2024 and 2026. Convert each PDF
using Poppler and keep its page breaks.

```sh
for pdf in cache/evidence/courts/tradcas-*.pdf cache/evidence/courts/lb-*.pdf; do
  pdftotext -layout "$pdf" "${pdf%.pdf}.txt"
done
curl -fsSL https://opendata.bma-abc.be/bma_abc_decisions.zip -o cache/evidence/courts/competition.zip
```

Save the [CURIA national case-law listing](https://curia.europa.eu/site/jcms/d2_5136/en/national-case-law)
as `cache/evidence/curia/national-case-law.html`. Save the listed French and Dutch
decision PDFs in the same directory using the filenames in the listing. Convert
them with `pdftotext -layout`, keeping the original basename and replacing `.pdf`
with `.txt`. The importer checks the judgment number, language and date against
the first page of the decision.

Save the French [Unia case-law bibliography](https://www.unia.be/fr/legislation-et-jurisprudence/jurisprudence)
in `cache/evidence/unia/`, following its pagination links. Use the filenames
`fr-001.html` through `fr-166.html` for the December 2026 snapshot. The
[search input checksums](results/coverage/search-inputs.sha256) identify the cached
PDFs and listing pages used for that snapshot.

Save the [Terra Laboris site plan](https://terralaboris.be/spip.php?page=plan) as
`cache/evidence/terra-laboris/plan.html`. Save its « Décisions publiées » topic
pages as `topic-ID.html` in the same directory, using the `id_rubrique` value as
the ID. The input checksums list all 21 topics used in the snapshot. The importer
keeps dated Belgian labour-court citations with a summary and a decision PDF link.

Save the archived English and German summaries using the Court's public
[press release API](https://en.const-court.be/apis).

```sh
mkdir -p cache/evidence/court-press
curl -fsS 'https://en.const-court.be/api/v2/media/press-releases-concerning-judgments?lang=en&withArchive=true' \
  -o cache/evidence/court-press/press-en.json
curl -fsS 'https://de.const-court.be/api/v2/media/press-releases-concerning-judgments?lang=de&withArchive=true' \
  -o cache/evidence/court-press/press-de.json
```

The Wallex search manifest records consolidated order pages for publications
whose Lex Iterata entries have only metadata. Save those source pages with
their Gazette identifier as the filename. The index checks their checksums
and canonical links. For legacy Wallex URLs it also verifies the Gazette
identifier against the pinned archive.

```sh
mkdir -p cache/evidence/wallex-search
python3 -c 'import json, sys; [print("-".join(filter(None, (row["numac"], row.get("part")))), row["url"]) for row in json.load(open(sys.argv[1]))]' \
  data/wallex-search-orders.json |
  while read -r identifier url; do
    curl -fsSL "$url" -o "cache/evidence/wallex-search/$identifier.html" || exit 1
    sleep 2
  done
```

```bash
court_args=()
for catalog_file in cache/search-court-??-????.json; do
  court_args+=(--court-catalog "$catalog_file")
done
python3 -m tools.search build \
  --archive cache/iterata.tar.gz \
  --justel-dir cache/legalize-be/be --codex-cache cache --gallilex-cache cache/gallilex \
  --cassation-dir cache/evidence/courts --competition-catalog cache/evidence/courts/competition.zip \
  --council-dir cache/evidence/curia --unia-dir cache/evidence/unia \
  --labour-dir cache/evidence/terra-laboris --wallex-dir cache/evidence/wallex-search \
  --court-press cache/evidence/court-press/press-en.json \
  --court-press cache/evidence/court-press/press-de.json \
  "${court_args[@]}"
```

The SQLite index supports exact identifiers and BM25 keyword search immediately.
For hybrid topic search, use a Python environment that supports ONNX Runtime,
download the checksum-pinned multilingual E5 model, and build the title and
passage vectors.

```sh
uv venv --python 3.13 cache/search-venv
uv pip install --python cache/search-venv/bin/python -r tools/requirements-search.txt
cache/search-venv/bin/python -m tools.search model
cache/search-venv/bin/python -m tools.search embed
cache/search-venv/bin/python -m tools.search embed-rulings
cache/search-venv/bin/python -m tools.search embed-legislation
cache/search-venv/bin/python -m tools.search status
cache/search-venv/bin/python -m tools.search query "energy contract cancellation" --limit 5
cache/search-venv/bin/python -m tools.search query "ECLI:BE:GHCC:2025:ARR.031" --kind Ruling
cache/search-venv/bin/python -m tools.search query \
  "recognition and funding for adult education organisations in the German-speaking Community" \
  --mode semantic --kind Legislation --source reflex-chrono
cache/search-venv/bin/python -m tools.search query "regular telework reimbursement annual flat rate" \
  --mode semantic --kind Legislation --source wallex
cache/search-venv/bin/python -m tools.search query "changing the members of the health advisory board" \
  --source pdg-gazette --from-date 2026-04-01 --to-date 2026-04-30
```

Search uses Markdown body text from Justel and Lex Iterata, Codex titles and headings,
Gallilex titles and topic metadata, Constitutional Court descriptions and dispositions, and published Court
of Cassation abstracts. The [Belgian Competition Authority catalog](https://www.belgiancompetition.be/en/decisions)
adds Brussels Court of Appeal listings with titles and official links. Entries in that
catalog can carry the regulator's underlying decision as their text, so the search
index uses the court listing metadata for those entries.
English and German press summaries link to the Court’s press release and share
the judgment’s ECLI. The Council of State input contributes the text of the verified judgments. The
Unia input contributes short French case summaries and links to the source records.
Terra Laboris contributes French summaries and links to the judgment PDFs. Its
structured dockets can be looked up directly, for example `2024/AM/337`.
`2015/AB/1.021` and `2015/AB/1021` resolve to the same docket.

Keyword search covers the indexed text. Embedding search ranks titles and overlapping
passages across languages. Passage search covers available ruling text, summaries and
abstracts, the text available in indexed Wallex versions, and the text or summaries
of verified Gazette acts from Etaamb, refLex Chrono, the German-speaking Community
and Brussels Local Powers, and Lex Iterata records with a direct Gazette scan link.
Results include the matching excerpt and the link to the source version that supplied it.
After appending records, rerun `embed` for the title vectors. Rerun
`embed-rulings` or `embed-legislation` after adding or editing searchable text in the
corresponding corpus. The commands reuse verified existing vectors.
In hybrid mode, matches to only some query terms receive
less weight than complete keyword matches. Use `--source`, `--language`
or `--kind Ruling` to narrow results.
`--mode keyword` and `--mode semantic` select one ranking method.
Pass `--from-date`, `--to-date` or both to restrict all search modes to records
with an adoption or decision date in the inclusive range. Date bounds exclude
undated records. Leave the date out of the topic text when using these bounds.
Verified German-language Gazette summaries are available under `--language de`.

Gallilex cards use local record numbers. Search also supports exact Gazette
number lookup for cards whose normalized title, promulgation date, publication
date and printed page uniquely match the archive. The following refresh
preserves the title vectors for existing Gallilex rows.

```sh
cache/search-venv/bin/python -m tools.search refresh-gallilex \
  --gallilex-cache cache/gallilex --archive cache/iterata.tar.gz
```

Reviewed Vlaamse Codex Gazette identifiers are stored in
`data/codex-gazette-links.json`. Both Lean generation and a fresh search build
use those identifiers. To apply the same corrections to an existing index,
run `cache/search-venv/bin/python -m tools.search refresh-codex`. Existing
vectors continue to resolve to the original Codex records.

Use `append-rulings` with the same court input flags to add decisions to an existing index,
or `append-publications` to add new verified records. Pass `--wallex-dir`
and `--wallex-archive cache/iterata.tar.gz` to append the Wallex orders from
the search manifest. Run `embed` afterward. The encoder reuses vectors from an append-only generation
when the previous row IDs and encoder revision agree. A complete SQLite rebuild
starts a new generation and requires a fresh vector build.
