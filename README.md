<!-- Generated from tools/README.template.md by tools/render_readme.py. Edit the template. -->
# belgian-law-lean

Belgian law as Lean 4 data:

- **Justel**, the consolidated legislation of all Belgian legislators:
  19,844 acts from a primary-legislation copy and verified supplements.
- **The [Vlaamse Codex](https://codex.vlaanderen.be)**: 40,010 documents of
  Flemish law, with their typed relations, as they were on 2026-12-09.
- **[Gallilex](https://gallilex.cfwb.be)**, the legislation of the French Community:
  27,765 normative texts, with their typed relations.
- **[Lex Iterata](https://refli.be/fr/lex)**: 225,943 publication identifiers
  beyond the Justel primary-legislation copy. The catalog includes federal, regional and community
  orders and decrees.

The data is the structure of each act and the references between acts. The Lean proof checker
then proves, for each block of references, the exact list of references that point at nothing.

> [!IMPORTANT]
> **This is not an official version of Belgian law.** It is a research project built from the
> open data of the Vlaamse Codex, on a copy of Justel and on Gallilex, with supplemental data
> from Lex Iterata. For the authoritative text, use https://codex.vlaanderen.be, Justel, Gallilex and the Belgisch
> Staatsblad.

Each number on this page comes from [`results/codex/counts.json`](results/codex/counts.json),
[`results/justel/counts.json`](results/justel/counts.json),
[`results/gallilex/counts.json`](results/gallilex/counts.json),
[`results/refli/counts.json`](results/refli/counts.json) or
[`results/codex/build.json`](results/codex/build.json). `tools/render_readme.py` fills them in. No count is
typed by hand.

## In one minute

Vlaamse Codex:

- **40,010** documents are in the index. That is each document id of the Codex.
- **40,010** documents have their structure in Lean: 445,008 headings and
  articles, of which 362,869 are articles and 360,063 have a version in force.
- **91,159** relation views point at a document. **13,752** relation views point at
  one version of one article.
- The Lean kernel checked all of them in **438** theorems.
- **1** document relations point at a document that is not in the Codex.
- **6** article relations point at an article that the target document does not have.
- **14** article relations state an article number that the target article does not have.

The method is that of [lean-dutch-law](https://github.com/degrootruben/lean-dutch-law). The
result is different, because the source is different. See [Limits](#limits).

## What the check proves

- A document relation that passes points at a document id that **exists** in the index.
- An article relation that passes points at an article that **exists** in the target document,
  with the article number that the relation states.
- The lists are exact. No failing relation is left out, and no passing relation is added.

## What it does not prove

- That a relation is correct in law. A relation "amended by" that names the wrong decree passes,
  if that decree exists.
- That the list of relations is complete. A relation that the Codex does not record is not in
  the data.
- Anything about a citation in the text of an article. The Codex does not tag those. This
  project does not search the text.
- Anything about the meaning of a rule. Interpretation stays with persons.
- That the Codex data is right. The check is only as good as the source.
- That a target in a fault list is absent from all of the data. The kernel reads the position
  that the generator claims; it does not search. A generator error can thus give a false fault.
  It can never give a false pass: a relation passes only if the kernel finds the stated id at
  the claimed position.

## Results

| Class | Views |
|---|---:|
| Document relation, target not in the index | **1** |
| Article relation, target document not in the index | **0** |
| Article relation, no such article in the target | **6** |
| Article relation, article number does not agree | **14** |

Files:

- [`results/codex/faults.csv.gz`](results/codex/faults.csv.gz): each relation of each class, also the classes kept apart.
- [`results/codex/theorems.csv.gz`](results/codex/theorems.csv.gz): each theorem and its number of faults.
- [`results/codex/counts.json`](results/codex/counts.json): all the numbers.

### Relation types in the data

| Host | Target | Type id | Name | Views |
|---|---|---:|---|---:|
| document | article | 1 | Wijzigt | 3 |
| document | article | 3 | Bekrachtigt | 3 |
| document | article | 5 | Zie ook | 9,932 |
| document | article | 6 | Gewijzigd bij | 14 |
| document | article | 7 | Opgeheven bij | 2,095 |
| document | article | 8 | Bekrachtigd bij | 26 |
| document | article | 9 | Ingetrokken bij | 19 |
| document | document | 1 | Wijzigt | 31,042 |
| document | document | 2 | Heft op | 6,780 |
| document | document | 3 | Bekrachtigt | 359 |
| document | document | 4 | Trekt in | 46 |
| document | document | 5 | Zie ook | 14,669 |
| document | document | 6 | Gewijzigd bij | 31,032 |
| document | document | 7 | Opgeheven bij | 6,780 |
| document | document | 8 | Bekrachtigd bij | 359 |
| document | document | 9 | Ingetrokken bij | 46 |
| article version | article | 1 | Gewijzigd bij | 767 |
| article version | article | 2 | Vervangen bij | 28 |
| article version | article | 3 | Ingevoegd bij | 244 |
| article version | article | 4 | Opgeheven bij | 291 |
| article version | article | 7 | Zie ook | 35 |
| article version | article | 8 | Wijzigt | 35 |
| article version | article | 10 | Voegt in | 6 |
| article version | article | 11 | Heft op | 253 |
| article version | article | 13 | Trekt in | 1 |
| article version | document | 5 | Zie ook | 46 |

The table counts each view that is in Lean, also the views that are kept apart. It does not count
the 11 second views of self-relations (see below).

A relation in the Codex is one record. The API shows it from both sides, with the same id and
the inverse name: "Wijzigt" on one side is "Gewijzigd bij" on the other side. This project
stores each side that it downloaded as one **view**. Thus the numbers above count views, not
source records.

A document that amends itself gives one record with both names, from one side. Lean keeps the
first view. The count check adds the 11 second views back.

### Checked by hand

The first run of the slice reported three relations whose article number did not agree. Each
one was read against the source data:

- Two relations state the number of an article with a period at the end. The contents table
  of the target document prints the same number without that period.
- One relation points at an annex and states no number.

None is an error in the law. Thus the adapter now drops one period at the end of an article
number, and a relation that states no number is not compared. This is the same rule that
lean-dutch-law uses for its names.

In the first slice, the one relation in the class "no version in force" was correct as reported:
the target article is in the contents table of its document, and that article has no version on
the snapshot date.

Document faults of the full run: The fault was read against the source: its target is a ministerial decree of 2026-12-09 that has no date in the Belgisch Staatsblad yet. That decree is not in the document list of the API. The fault is thus in the source data, not in the reader.

## Kept apart, never added to the fault count

| Class | Views | Note |
|---|---:|---|
| Target article has no version in force | 56 | the article is in the data, without a current version |
| Target is not the version in force | 5,432 | an older or a future version of a live article |
| Target document has no content in the Codex | 19 | the target cannot be checked |
| Target document has no data in Lean | 0 | not in Lean, not checked |

The Codex lists only the versions in force in its contents table. Thus an older version is not
in the data, and the check cannot say if such a version exists.

## Justel citations and supplemental coverage

[Justel](https://www.ejustice.just.fgov.be/cgi_loi/welcome.pl) is the consolidated legislation of
the Belgisch Staatsblad. Its site disallows automated download of act pages in `robots.txt`, and
this project obeys that. The project reads
[legalize-be](https://github.com/legalize-dev/legalize-be) instead: a public Git copy of the
Justel acts in French, as Markdown. The data is of commit `8092d7344a399b7fd54c5c2df4910c089addcf10`. The copy
states the licence "Licence ouverte / open data fédéral belge (CC0 par défaut)".
The adapter is `tools/sources/legalize.py`.

The copy contributes **17,744** acts. Verified dossiers from
Lex Iterata and reviewed official sources add **2,100** citation targets with
**14,984** relations. Verified locators resolve
**14,856** to an article,
**9** to an article range,
**59** to a judgment disposition and
**60** to a Gazette notice passage. Reviewed corrections account
for 577 restored relations and preserve the original citation
kind. Each correction records its source in [the dossier corrections](data/justel-dossier-corrections.json).
Additional headings are recorded with their source and checksum in the
[article evidence](data/justel-article-evidence.json).
The [article range report](results/justel/article_ranges.csv.gz) lists each
verified member of a range.
The [unmatched citations](results/justel/unmatched_articles.csv.gz) list the
0 restored relations still awaiting a verified provision.

- The combined Justel namespace holds 380,207 article nodes.
  3,263 article headings repeat a label of the same act. The first one counts.
- A Justel act has one machine-readable reference: the amendment note, for example
  `<L 2003-01-23/42, art. 62, …>`. It cites an act by its dossier number and one article of that
  act. Each note gives one relation.
- **149,827** relations have a target document. The kernel checked them in
  2,250 theorems.
- 0 relations still lack target data across
  0 cited dossiers. The
  [unresolved dossier report](results/justel/unresolved_dossiers.csv.gz) gives the counts by dossier
  and citation kind.
- 1,257 references name an act and no article, for example
  `<Voir CN : 1947-08-29/30>`. They are not relations.

| Class | Relations |
|---|---:|
| Target act is not in the index | **0** |
| Target act has no imported article structure | 661 |
| No such article in the target act | **1,547** |

**Most entries of "no such article" are not errors in the law.** Justel shows an amending act
without its amending articles: those articles are in the text of the act that they changed. A
note cites the amending article that made the change. Thus the target act exists, and the cited
article is not in its consolidated text. Other entries come from the copy:
302 entries cite a label that the target act holds on a plain line
that starts with "Article", without a heading. The reader does not take such lines as articles,
because some of them are quoted text of an amendment. The list is exact, and each entry is in
[`results/justel/faults.csv.gz`](results/justel/faults.csv.gz).

The article order in the copy is not the order of the act. Thus the data holds the articles of
each act, without the heading tree.

## Gallilex: French Community

[Gallilex](https://gallilex.cfwb.be) is the legislation database of the French Community
(Fédération Wallonie-Bruxelles). Most of its normative texts are decrees and orders of the
French Community. The set also holds federal texts, court decisions and texts of other levels. Its
sitemap lists 42,585 documents: normative texts, circulars and acts of
delegation. This project downloads each normative text at one request for each 10 seconds, as
the `robots.txt` of the site asks. The download started on 2026-12-10. The
adapter is `tools/sources/gallilex.py`.

Each text page states the date, the legal kind, and typed relations to other Gallilex
documents: "Modifie", "Est modifié par", "Abroge", "Est abrogé par", the reference texts and
the connected texts. The text itself is a PDF. **The text is not in Lean, and the articles are
not in Lean.** The data holds the acts and their relations.

- **27,765** normative texts are in Lean. 0
  normative texts of the sitemap are not downloaded. The circulars and the acts of delegation
  are not downloaded. All of them are in the index without data.
- **87,163** relation views. The kernel checked them in
  218 theorems.
- **40** relations point at a document that is not in the sitemap.

The faults were read by hand: each target is a recent text whose id the sitemap of the download date does not list. The page of the host text names it, with a date from 2026-11-13 to 2026-12-01.

80 relation rows on the pages are empty: they show no link, and no text
other than an empty label.
They are not relations. The count check adds them back to the relation views, so that the total
agrees with the rows on the pages.

A relation between two normative texts is shown on the pages of both texts ("Modifie" and "Est
modifié par"), so the numbers count views. A relation with a circular or an act of delegation is
shown only on the page of the normative text, because the other page is not downloaded. A decree of the French Community is in Gallilex and in Justel, with two ids. This
project does not link the two.

## How it works

1. **Download.** `tools/fetch.py` requests the Codex API at one request for each second. Each
   reply goes to a cache. A cached URL is never requested again.
2. **Records.** `tools/sources/codex.py` converts the source JSON to neutral records
   (`tools/records.py`). A second source needs only a second adapter.
3. **Data.** `tools/generate.py` writes one Lean value for each document (`BeLaw/Codex/D/`): id, NUMAC,
   type, date, flags, and each heading and article with its parent. **The article text is not
   in Lean.**
4. **Relations.** Each relation view is a Lean value (`BeLaw/Codex/C/`) with the target it claims and
   the position where that target must be in the data.
5. **Proofs.** For each block of at most 400 relations, theorems state the exact
   list of each class. `decide +kernel` proves them with the functions of
   [`BeLaw/Basic.lean`](BeLaw/Basic.lean). The kernel reads each claimed position and compares.
   One wrong position, or a list with one entry too many or too few, fails the build.

`lake build` checks all theorems: 438 for the Codex, 2,250 for Justel
and 218 for Gallilex. The Justel and Gallilex data follow the same steps from
their adapters on. Core Lean 4.36.0 only: no Mathlib, no
`native_decide`, no `sorry`, no axioms. `tools/check_lean_source.py` enforces this.
`tools/check_counts.py` compares the number of relations in the Lean text with `counts.json`
and with the number that the source states.

## Lex Iterata publication catalog

`BeLaw.Refli` combines 227 French annual index pages and the
[Lex Iterata Markdown archive](https://github.com/hypered/iterata-md) at revision
`3b8b810def0d8fcf1749e432af5d70b3146abb03`. The archive contains 242,434 publications.
0 archive records lack a confirmed publication identifier.
The [category counts](results/refli/counts.json) include federal, regional and community orders.

The catalog has 126,440 verified dossiers and 111,295
publications with article headings. Confirmed ELI records use the ELI act date unless a
reviewed Gazette signature or erratum supplies the adoption date. Gazette records
with an unknown act date leave that field empty. The `inForce` flag remains false because the
import establishes publication and article structure. For alphanumeric identifiers,
`sid = 10^17 + base36(identifier)` and the numeric-only `numac` field is zero.

The [frozen inputs](data/refli.json.gz) preserve the original publication identifiers and archive
fingerprint. The [Codex crosswalk](results/refli/codex_links.csv.gz) contains
25,940 exact NUMAC matches and includes the Justel dossier where verified.
Catalog counts include separately indexed translations or corrections where the sources list them.
The [official catalog comparison](docs/legal-coverage.md) explains the scope of the catalog
counts and the exact NUMAC sample. The [official supplements](data/official-publications.json)
record Brussels orders verified against that sample.

## Search for AI tools

The local search command returns JSON with publication identifiers, dates, source links
and excerpts. It accepts French, Dutch and English topic queries in hybrid mode. Exact
NUMAC, dossier, court judgment numbers and ECLI queries use the indexed
identifiers. The index searches legislation, Constitutional Court judgment descriptions,
bilingual Court of Cassation abstracts, Brussels competition-appeal listings, Council of
State decisions from CURIA, Belgian case summaries from Unia and labour-court summaries
from Terra Laboris.
The optional ruling vectors search overlapping passages across the available
text of each indexed decision, including rulings catalogued by number alone.
Semantic hits can return the passage that matched and link to the source record
or the relevant page in the court's publication.

```sh
cache/search-venv/bin/python -m tools.search query "privacy limits on passenger data retention" --kind Ruling
```

[Build and query the search index](REPRODUCE.md#local-search-index).

## Limits

- **The full Codex, at document level.** Each of the 40,010 documents
  of the index is in the data, with its document relations. Article-hosted relations come only from the documents of the `deep` list in
  [`slice/codex-slice.json`](slice/codex-slice.json), and only for versions in force.
  A relation from an article to an article is thus in the data only for the documents of
  the `deep` list.
- **Partial Justel coverage.** The primary copy, mirror indexes and confirmed dossier evidence
  have different scopes. The catalog counts publications and the source provides article headings
  for a subset. Some cited publications still lack the article structure needed to verify the cited label.
- **Languages.** The Codex data is Dutch. The Justel and Gallilex data is French.
- **No articles for Gallilex.** Its text is a PDF; only the acts and their relations are in Lean.
- **Regional completeness.** The mirror provides regional secondary legislation at catalog level.
  Completeness against Wallex or the other official catalogs remains unverified.
- **Source-local IDs.** The Codex crosswalk uses exact NUMAC matches. Gallilex uses its own IDs.
- **No version history.** The datasets provide snapshots of the source views.
- **No mirror check.** The two sides of a relation are one source record, so a check that each
  relation has its inverse proves nothing. In the first slice, each relation id that was downloaded
  from both sides is the same record with host and target exchanged.
- **Type ids.** A relation type id has a meaning only together with the kind of the host and
  the kind of the target. The same id has another name in another of the four relation calls.
- **The data licence is not verified.** See below.

## Sources and licence

- **Data:** Vlaamse Codex open data API, `https://codex.opendata.api.vlaanderen.be/api`. The
  licence of this API is not verified. Do not publish the generated data before that is clear.
- **Lex Iterata:** [public French ELI indexes and act pages](https://refli.be/fr/lex) and the
  [bulk Markdown archive](https://github.com/hypered/iterata-md).
- **Justel:** the `legalize-be` copy, https://github.com/legalize-dev/legalize-be. A third
  party made the copy from Justel. Justel is not an official version of the law.
- **Gallilex:** https://gallilex.cfwb.be, downloaded at one request for each 10 seconds.
- **Code:** MIT, see [LICENSE](LICENSE). The licence covers the code, not the law.

## Reproduce

`tools/run-all.sh` runs the full pipeline. The Codex cache holds 121,616 replies. Each one
is one request, at one request for each second. The recorded clean build before the
Lex Iterata supplement took 363 seconds.
Details: [REPRODUCE.md](REPRODUCE.md).

## Related work

- [degrootruben/lean-dutch-law](https://github.com/degrootruben/lean-dutch-law): the model for
  this project. It checks the tagged cross-references of all Dutch national law.
- [richardsondx/lean-canadian-law](https://github.com/richardsondx/lean-canadian-law) and
  [lexifina/lean-us-law](https://github.com/lexifina/lean-us-law): the origin of the method.
