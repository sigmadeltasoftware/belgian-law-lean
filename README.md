<!-- Generated from tools/README.template.md by tools/render_readme.py. Edit the template. -->
# belgian-law-lean

Belgian law as Lean 4 data, from two sources:

- **Justel**, the consolidated legislation of all Belgian legislators:
  17,744 acts. That is the Constitution, the federal laws, the decrees
  of the regions and communities, and the Brussels ordinances.
- **The [Vlaamse Codex](https://codex.vlaanderen.be)**: 200 documents of
  Flemish law, with their typed relations, as they were on 2026-12-09.

The data is the structure of each act and the references between acts. The Lean proof checker
then proves, for each block of references, the exact list of references that point at nothing.

> [!IMPORTANT]
> **This is not an official version of Belgian law.** It is a research project built from the
> open data of the Vlaamse Codex and on a copy of Justel. It can contain errors. For the
> authoritative text, use https://codex.vlaanderen.be, Justel and the Belgisch Staatsblad.

Each number on this page comes from [`results/codex/counts.json`](results/codex/counts.json),
[`results/justel/counts.json`](results/justel/counts.json) or
[`results/codex/build.json`](results/codex/build.json). `tools/render_readme.py` fills them in. No number is
typed by hand.

## In one minute

Vlaamse Codex:

- **40,010** documents are in the index. That is each document id of the Codex.
- **200** documents have their structure in Lean: 12,422 headings and
  articles, of which 9,293 are articles and 9,052 have a version in force.
- **2,403** relation views point at a document. **1,634** relation views point at
  one version of one article.
- The Lean kernel checked all of them in **37** theorems.
- **0** document relations point at a document that is not in the Codex.
- **0** article relations point at an article that the target document does not have.
- **0** article relations state an article number that the target article does not have.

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
| Document relation, target not in the index | **0** |
| Article relation, target document not in the index | **0** |
| Article relation, no such article in the target | **0** |
| Article relation, article number does not agree | **0** |

Files:

- [`results/codex/faults.csv.gz`](results/codex/faults.csv.gz): each relation of each class, also the classes kept apart.
- [`results/codex/theorems.csv.gz`](results/codex/theorems.csv.gz): each theorem and its number of faults.
- [`results/codex/counts.json`](results/codex/counts.json): all the numbers.

### Relation types in the data

| Host | Target | Type id | Name | Views |
|---|---|---:|---|---:|
| document | article | 1 | Wijzigt | 1 |
| document | article | 5 | Zie ook | 16 |
| document | article | 7 | Opgeheven bij | 9 |
| document | document | 1 | Wijzigt | 1,240 |
| document | document | 2 | Heft op | 113 |
| document | document | 3 | Bekrachtigt | 7 |
| document | document | 5 | Zie ook | 368 |
| document | document | 6 | Gewijzigd bij | 588 |
| document | document | 7 | Opgeheven bij | 39 |
| document | document | 8 | Bekrachtigd bij | 2 |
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

The table counts each view that was downloaded, also the views that are kept apart.

A relation in the Codex is one record. The API shows it from both sides, with the same id and
the inverse name: "Wijzigt" on one side is "Gewijzigd bij" on the other side. This project
stores each side that it downloaded as one **view**. Thus the numbers above count views, not
source records.

### Checked by hand

The first run of the slice reported three relations whose article number did not agree. Each
one was read against the source data:

- Two relations state the number of an article with a period at the end. The contents table
  of the target document prints the same number without that period.
- One relation points at an annex and states no number.

None is an error in the law. Thus the adapter now drops one period at the end of an article
number, and a relation that states no number is not compared. This is the same rule that
lean-dutch-law uses for its names.

The one relation in the class "no version in force" is correct as reported: the target article
is in the contents table of its document, and that article has no version on the snapshot date.

## Kept apart, never added to the fault count

| Class | Views | Note |
|---|---:|---|
| Target article has no version in force | 1 | the article is in the data, without a current version |
| Target is not the version in force | 30 | an older or a future version of a live article |
| Target document has no content in the Codex | 0 | the target cannot be checked |
| Target document is outside the slice | 52 | not in Lean, not checked |

The Codex lists only the versions in force in its contents table. Thus an older version is not
in the data, and the check cannot say if such a version exists.

## Justel: all primary legislation

[Justel](https://www.ejustice.just.fgov.be/cgi_loi/welcome.pl) is the consolidated legislation of
the Belgisch Staatsblad. Its site disallows automated download of act pages in `robots.txt`, and
this project obeys that. The project reads
[legalize-be](https://github.com/legalize-dev/legalize-be) instead: a public Git copy of the
Justel acts in French, as Markdown. The data is of commit `8092d7344a399b7fd54c5c2df4910c089addcf10`. The copy
states the licence "Licence ouverte / open data fédéral belge (CC0 par défaut)".
The adapter is `tools/sources/legalize.py`.

The copy holds the primary legislation only. Royal decrees, ministerial decrees and the orders
of the regional governments are not in it.

- **17,744** acts are in Lean, with 355,258 articles.
  3,263 article headings repeat a label of the same act; the first one counts.
- A Justel act has one machine-readable reference: the amendment note, for example
  `<L 2003-01-23/42, art. 62, …>`. It cites an act by its dossier number and one article of that
  act. Each note gives one relation.
- **134,856** relations point at an act of the copy. The kernel checked them in
  2,028 theorems.
- 14,985 relations point at an act that is not in the copy,
  for example a royal decree, a ministerial decree or an order of a regional government. They
  are not in Lean and are not checked.
- 1,243 references name an act and no article, for example
  `<Voir CN : 1947-08-29/30>`. They are not relations.

| Class | Relations |
|---|---:|
| Target act is not in the index | **0** |
| Target act has no article in the copy | 661 |
| No such article in the target act | **1,569** |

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

`lake build` checks all theorems: 37 for the Codex and 2,028 for Justel.
The Justel data follows the same steps from its adapter on. Core Lean 4.36.0 only: no Mathlib, no
`native_decide`, no `sorry`, no axioms. `tools/check_lean_source.py` enforces this.
`tools/check_counts.py` compares the number of relations in the Lean text with `counts.json`
and with the number that the source states.

## Limits

- **A slice, not the full Codex.** The slice is a breadth-first walk over document relations
  from one seed document ([`slice/codex-slice.json`](slice/codex-slice.json)). The full run
  needs a download of more than one day. See [REPRODUCE.md](REPRODUCE.md).
- **Primary legislation only for Justel.** The copy has no royal decrees, ministerial decrees
  or orders of a regional government. Those are only in Justel itself, whose site disallows an
  automated download.
- **Languages.** The Codex data is Dutch. The Justel data is French.
- **No link between the sources.** A Flemish decree is in both sources, with two ids.
- **No history.** The data holds the versions in force on the snapshot date.
- **Article-hosted relations** are downloaded only for a part of the slice (the `deep` list in
  the slice file), and only for versions in force.
- **No mirror check.** The two sides of a relation are one source record, so a check that each
  relation has its inverse proves nothing. In the slice, each relation id that was downloaded
  from both sides is the same record with host and target exchanged.
- **Type ids.** A relation type id has a meaning only together with the kind of the host and
  the kind of the target. The same id has another name in another of the four relation calls.
- **The data licence is not verified.** See below.

## Sources and licence

- **Data:** Vlaamse Codex open data API, `https://codex.opendata.api.vlaanderen.be/api`. The
  licence of this API is not verified. Do not publish the generated data before that is clear.
- **Justel:** the `legalize-be` copy, https://github.com/legalize-dev/legalize-be. A third
  party made the copy from Justel. Justel is not an official version of the law.
- **Code:** MIT, see [LICENSE](LICENSE). The licence covers the code, not the law.

## Reproduce

`tools/run-all.sh` runs the full pipeline. The cache holds 4,392 replies. Each one
is one request, at one request for each second. `lake build` from a clean state took
366 seconds.
Details: [REPRODUCE.md](REPRODUCE.md).

## Related work

- [degrootruben/lean-dutch-law](https://github.com/degrootruben/lean-dutch-law): the model for
  this project. It checks the tagged cross-references of all Dutch national law.
- [richardsondx/lean-canadian-law](https://github.com/richardsondx/lean-canadian-law) and
  [lexifina/lean-us-law](https://github.com/lexifina/lean-us-law): the origin of the method.
