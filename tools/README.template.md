# belgian-law-lean

Belgian law as Lean 4 data, from three sources:

- **Justel**, the consolidated legislation of all Belgian legislators:
  {{justel_documents_with_data|,}} acts. That is the Constitution, the federal laws, the decrees
  of the regions and communities, and the Brussels ordinances.
- **The [Vlaamse Codex](https://codex.vlaanderen.be)**: {{documents_with_data|,}} documents of
  Flemish law, with their typed relations, as they were on {{snapshot_date}}.
- **[Gallilex](https://gallilex.cfwb.be)**, the legislation of the French Community:
  {{gallilex_documents_with_data|,}} normative texts, with their typed relations.

The data is the structure of each act and the references between acts. The Lean proof checker
then proves, for each block of references, the exact list of references that point at nothing.

> [!IMPORTANT]
> **This is not an official version of Belgian law.** It is a research project built from the
> open data of the Vlaamse Codex, on a copy of Justel and on Gallilex. It can contain errors. For
> the authoritative text, use https://codex.vlaanderen.be, Justel, Gallilex and the Belgisch
> Staatsblad.

Each number on this page comes from [`results/codex/counts.json`](results/codex/counts.json),
[`results/justel/counts.json`](results/justel/counts.json),
[`results/gallilex/counts.json`](results/gallilex/counts.json) or
[`results/codex/build.json`](results/codex/build.json). `tools/render_readme.py` fills them in. No count is
typed by hand.

## In one minute

Vlaamse Codex:

- **{{documents_indexed|,}}** documents are in the index. That is each document id of the Codex.
- **{{documents_with_data|,}}** documents have their structure in Lean: {{nodes|,}} headings and
  articles, of which {{articles|,}} are articles and {{articles_live|,}} have a version in force.
- **{{doc_rels|,}}** relation views point at a document. **{{art_rels|,}}** relation views point at
  one version of one article.
- The Lean kernel checked all of them in **{{theorems|,}}** theorems.
- **{{doc_faults|,}}** document relations point at a document that is not in the Codex.
- **{{art_faults|,}}** article relations point at an article that the target document does not have.
- **{{art_nr_faults|,}}** article relations state an article number that the target article does not have.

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
| Document relation, target not in the index | **{{doc_faults|,}}** |
| Article relation, target document not in the index | **{{art_doc_faults|,}}** |
| Article relation, no such article in the target | **{{art_faults|,}}** |
| Article relation, article number does not agree | **{{art_nr_faults|,}}** |

Files:

- [`results/codex/faults.csv.gz`](results/codex/faults.csv.gz): each relation of each class, also the classes kept apart.
- [`results/codex/theorems.csv.gz`](results/codex/theorems.csv.gz): each theorem and its number of faults.
- [`results/codex/counts.json`](results/codex/counts.json): all the numbers.

### Relation types in the data

{{relation_types_table}}

The table counts each view that is in Lean, also the views that are kept apart. It does not count
the {{self_mirrors|,}} second views of self-relations (see below).

A relation in the Codex is one record. The API shows it from both sides, with the same id and
the inverse name: "Wijzigt" on one side is "Gewijzigd bij" on the other side. This project
stores each side that it downloaded as one **view**. Thus the numbers above count views, not
source records.

A document that amends itself gives one record with both names, from one side. Lean keeps the
first view. The count check adds the {{self_mirrors|,}} second views back.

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

The full run reported {{doc_faults|,}} document fault(s). The fault of the run of 2026-12-12 was read
against the source: its target is a ministerial decree of 2026-12-09 that has no date in the
Belgisch Staatsblad yet. That decree is not in the document list of the API. The fault is thus
in the source data, not in the reader.

## Kept apart, never added to the fault count

| Class | Views | Note |
|---|---:|---|
| Target article has no version in force | {{art_not_live|,}} | the article is in the data, without a current version |
| Target is not the version in force | {{art_old_ver|,}} | an older or a future version of a live article |
| Target document has no content in the Codex | {{art_no_content|,}} | the target cannot be checked |
| Target document has no data in Lean | {{art_rels_target_not_fetched|,}} | not in Lean, not checked |

The Codex lists only the versions in force in its contents table. Thus an older version is not
in the data, and the check cannot say if such a version exists.

## Justel: all primary legislation

[Justel](https://www.ejustice.just.fgov.be/cgi_loi/welcome.pl) is the consolidated legislation of
the Belgisch Staatsblad. Its site disallows automated download of act pages in `robots.txt`, and
this project obeys that. The project reads
[legalize-be](https://github.com/legalize-dev/legalize-be) instead: a public Git copy of the
Justel acts in French, as Markdown. The data is of commit `{{justel_source_commit}}`. The copy
states the licence "Licence ouverte / open data fédéral belge (CC0 par défaut)".
The adapter is `tools/sources/legalize.py`.

The copy holds the primary legislation only. Royal decrees, ministerial decrees and the orders
of the regional governments are not in it.

- **{{justel_documents_with_data|,}}** acts are in Lean, with {{justel_articles|,}} articles.
  {{justel_repeated_labels|,}} article headings repeat a label of the same act; the first one counts.
- A Justel act has one machine-readable reference: the amendment note, for example
  `<L 2003-01-23/42, art. 62, …>`. It cites an act by its dossier number and one article of that
  act. Each note gives one relation.
- **{{justel_art_rels|,}}** relations point at an act of the copy. The kernel checked them in
  {{justel_theorems|,}} theorems.
- {{justel_art_rels_target_not_fetched|,}} relations point at an act that is not in the copy,
  for example a royal decree, a ministerial decree or an order of a regional government. They
  are not in Lean and are not checked.
- {{justel_source_without_article|,}} references name an act and no article, for example
  `<Voir CN : 1947-08-29/30>`. They are not relations.

| Class | Relations |
|---|---:|
| Target act is not in the index | **{{justel_art_doc_faults|,}}** |
| Target act has no article in the copy | {{justel_art_no_content|,}} |
| No such article in the target act | **{{justel_art_faults|,}}** |

**Most entries of "no such article" are not errors in the law.** Justel shows an amending act
without its amending articles: those articles are in the text of the act that they changed. A
note cites the amending article that made the change. Thus the target act exists, and the cited
article is not in its consolidated text. Other entries come from the copy:
{{justel_cited_plain_lines|,}} entries cite a label that the target act holds on a plain line
that starts with "Article", without a heading. The reader does not take such lines as articles,
because some of them are quoted text of an amendment. The list is exact, and each entry is in
[`results/justel/faults.csv.gz`](results/justel/faults.csv.gz).

The article order in the copy is not the order of the act. Thus the data holds the articles of
each act, without the heading tree.

## Gallilex: French Community

[Gallilex](https://gallilex.cfwb.be) is the legislation database of the French Community
(Fédération Wallonie-Bruxelles). Most of its normative texts are decrees and orders of the
French Community. The set also holds federal texts, court decisions and texts of other levels. Its
sitemap lists {{gallilex_documents_indexed|,}} documents: normative texts, circulars and acts of
delegation. This project downloads each normative text at one request for each 10 seconds, as
the `robots.txt` of the site asks. The download started on {{gallilex_snapshot_date}}. The
adapter is `tools/sources/gallilex.py`.

Each text page states the date, the legal kind, and typed relations to other Gallilex
documents: "Modifie", "Est modifié par", "Abroge", "Est abrogé par", the reference texts and
the connected texts. The text itself is a PDF. **The text is not in Lean, and the articles are
not in Lean.** The data holds the acts and their relations.

- **{{gallilex_documents_with_data|,}}** normative texts are in Lean. {{gallilex_texts_not_downloaded|,}}
  normative texts of the sitemap are not downloaded. The circulars and the acts of delegation
  are not downloaded. All of them are in the index without data.
- **{{gallilex_doc_rels|,}}** relation views. The kernel checked them in
  {{gallilex_theorems|,}} theorems.
- **{{gallilex_doc_faults|,}}** relations point at a document that is not in the sitemap.

The faults were read by hand: each target is a recent text whose id the sitemap of the
download date does not list. The page of the host text names it, with a date in the four weeks before the download.

{{gallilex_empty_rows|,}} relation rows on the pages are empty: they show no link, and no text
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
5. **Proofs.** For each block of at most {{block_size}} relations, theorems state the exact
   list of each class. `decide +kernel` proves them with the functions of
   [`BeLaw/Basic.lean`](BeLaw/Basic.lean). The kernel reads each claimed position and compares.
   One wrong position, or a list with one entry too many or too few, fails the build.

`lake build` checks all theorems: {{theorems|,}} for the Codex, {{justel_theorems|,}} for Justel
and {{gallilex_theorems|,}} for Gallilex. The Justel and Gallilex data follow the same steps from
their adapters on. Core Lean {{lean_version}} only: no Mathlib, no
`native_decide`, no `sorry`, no axioms. `tools/check_lean_source.py` enforces this.
`tools/check_counts.py` compares the number of relations in the Lean text with `counts.json`
and with the number that the source states.

## Limits

{{codex_scope}}
- **Primary legislation only for Justel.** The copy has no royal decrees, ministerial decrees
  or orders of a regional government. Those are only in Justel itself, whose site disallows an
  automated download.
- **Languages.** The Codex data is Dutch. The Justel and Gallilex data is French.
- **No articles for Gallilex.** Its text is a PDF; only the acts and their relations are in Lean.
- **Missing secondary legislation.** The orders of the Walloon, Brussels and German-speaking
  governments are not in the data. Wallex, the Walloon database, has no public list of its acts.
- **No link between the sources.** A Flemish decree is in both sources, with two ids.
- **No history.** The data holds the versions in force on the snapshot date.
- **No mirror check.** The two sides of a relation are one source record, so a check that each
  relation has its inverse proves nothing. In the first slice, each relation id that was downloaded
  from both sides is the same record with host and target exchanged.
- **Type ids.** A relation type id has a meaning only together with the kind of the host and
  the kind of the target. The same id has another name in another of the four relation calls.
- **The data licence is not verified.** See below.

## Sources and licence

- **Data:** Vlaamse Codex open data API, `https://codex.opendata.api.vlaanderen.be/api`. The
  licence of this API is not verified. Do not publish the generated data before that is clear.
- **Justel:** the `legalize-be` copy, https://github.com/legalize-dev/legalize-be. A third
  party made the copy from Justel. Justel is not an official version of the law.
- **Gallilex:** https://gallilex.cfwb.be, downloaded at one request for each 10 seconds.
- **Code:** MIT, see [LICENSE](LICENSE). The licence covers the code, not the law.

## Reproduce

`tools/run-all.sh` runs the full pipeline. The Codex cache holds {{cached_replies|,}} replies. Each one
is one request, at one request for each second. `lake build` from a clean state took
{{build_seconds|,}} seconds.
Details: [REPRODUCE.md](REPRODUCE.md).

## Related work

- [degrootruben/lean-dutch-law](https://github.com/degrootruben/lean-dutch-law): the model for
  this project. It checks the tagged cross-references of all Dutch national law.
- [richardsondx/lean-canadian-law](https://github.com/richardsondx/lean-canadian-law) and
  [lexifina/lean-us-law](https://github.com/lexifina/lean-us-law): the origin of the method.
