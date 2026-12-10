# Belgian law as Lean data: design

Date: 2026-12-10. Status: approved by the autonomous run (`recurse-to-completion`). The owner did not read the final text.

## Intent

The project turns Belgian law into Lean 4 data.
The data holds the structure of each document and the typed relations between documents.
The Lean kernel then proves the exact list of relations that are wrong.

The model is [`degrootruben/lean-dutch-law`](https://github.com/degrootruben/lean-dutch-law).
The owner stated the goal as "Belgian law as Lean data".
The cross-reference check is a result of the data. It is not the goal.

## Why the Belgian project differs from the Dutch project

- The Dutch official XML tags each cross-reference with a target. The Dutch kernel check uses those tags.
- Justel, the federal source, has no such tags. One sample, the Strafwetboek, has links to Staatsblad PDFs only.
- The Dutch project measured 8% to 15% precision for citations found by text patterns. This project does not use text patterns.
- The Vlaamse Codex has an open JSON API with ids, a structure tree, dated article versions, and typed relations.

Thus the first source is the Vlaamse Codex. Justel is the second source, in a later project.

## Goals

1. Each document in the Vlaamse Codex is a Lean value: id, NUMAC, type, date, flags, and structure tree.
2. Each document relation and each article relation is a Lean value.
3. The kernel proves, for each block of relations, the exact list of faults.
4. Each number in the README comes from `results/counts.json`. The generator writes that file.
5. A second source can be added with a new adapter. The Lean schema and the generator do not change.
6. A person with the repository and the network can repeat the full result.

## Non-goals

- Justel, Wallex, Gallilex, and the Brussels sources. They come after this project.
- French and German text. The Codex is Dutch only.
- Article text in Lean. The text stays in the download cache.
- The history of a document. The data holds the versions in force on the snapshot date.
- Citations in plain text.
- Interpretation of the law.

## Anti-goals

The project fails, even if the build passes, if one of these occurs:

- The README or the data implies that this is an official version of the law.
- A number in the README is typed by hand.
- A proof uses `native_decide`, `sorry`, an axiom, or Mathlib.
- A fault list is correct only because the generator and the check share one bug. See "Proof of the checks".
- The download puts a heavy load on the Codex API.
- The result cannot be repeated from a clean clone.

## Constraints

- **Source:** `https://codex.opendata.api.vlaanderen.be/api`. Swagger: `/swagger/docs/v1`.
- **Size:** 40,010 documents on 2026-12-09 (`TotaalAantal`). The list call returns 500 documents for each request.
- **Snapshot date:** the value of `/WetgevingDocument/BijgewerktTot` at download time.
- **Calls for each document:** `VolledigDocument` (metadata, `Inhoudstafel`, and text), `DocumentRelaties`, `ArtikelversieRelaties`.
  The `Info` block of `VolledigDocument` was `null` in both samples, so the two relation calls are necessary.
- **Download cost:** about 120,000 requests. At one request for each second, that is about 33 hours.
- **Licence of the data:** not verified. The swagger `license` field is a placeholder. See "Open items".
- **Tools on this machine:** `lean`, `lake`, and `elan` are not installed. Python 3 and `gh` are available.
- **Kernel cost:** the Dutch build of 116,405 theorems took 1 h 53 min. A list lookup of 5,000 references took 29 s and 4.0 GB; a tree lookup took 11 s and 2.2 GB.

### What the API returns (measured on documents 1000001 and 1018092)

| Call | Content |
|---|---|
| `WetgevingDocument/{id}` | `Id`, `Numac`, `Opschrift`, `Datum`, `WetgevingDocumentType`, `IsFederaal`, `HeeftInhoud`, `StartDatum`, `EindDatum` |
| `VolledigDocument` → `Inhoudstafel` | Tree of `H` (heading), `A` (article), `AV` (article version with `StartDatum`, `EindDatum`). Each item has an `Id`. Document 1018092: 219 `H`, 419 `A`, 414 `AV`. |
| `DocumentRelaties` | `WetgevingDocumentId` (target), `RelatieTypeId`, `RelatieType`. Types seen: 1 `Wijzigt`, 2 `Heft op`, 5 `Zie ook`, 6 `Gewijzigd bij`. |
| `ArtikelversieRelaties` | `WetgevingDocumentId`, `WetgevingArtikelId`, `WetgevingArtikelVersieId`, `ArtikelNummer`, `RelatieTypeId` |
| `HoofdstukVersieRelaties` | HTTP 404 on both samples. Not used. |

Types 3 and 4 were not seen. The full type list is not in the swagger. The builder reads it from the data.

### Findings of the builder check (verified on the API, 2026-12-10)

- **A relation is one record with two views.** Document 1018092 lists an `ArtRel` with `Id` 1001278 to article version 1162426.
  `WetgevingArtikelVersie/1162426/DocumentRelaties` returns the same `Id` 1001278, with 1018092 as the target.
- **Some relations have an article version as host.** `WetgevingArtikelVersie/1162426/ArtikelversieRelaties` returns a relation with `RelatieTypeId` 7 `Zie ook` to another article version.
  No document-level call returns that relation. `WetgevingDocument/1019755/ArtikelversieRelaties` returns 0.
- **A document without content can have relations.** Document 1006784 (`Gerechtelijk wetboek`, `HeeftInhoud = false`) has 59 document relations and an empty structure.
- **Share with content:** 1,502 of 2,500 sampled documents have `HeeftInhoud = true`, about 60%.
- **Cost of article-hosted relations:** two more requests for each article version. Document 1018092 has 414 versions.
  The total number of article versions is not known. The slice measures it.

## Approaches

Three ways were considered. The owner picked the first.

1. **Port the Dutch pipeline, with one adapter for each source. (Picked.)**
   Python downloads and caches. An adapter converts source JSON to neutral records. A generator writes Lean modules. `decide +kernel` proves the fault lists.
   Trade-off: two languages. The method has a record at 22,377 documents, and Justel later needs only an adapter.
2. **Generator in Lean (`lake exe`).** Schema and generator cannot drift apart. It is slower to write, and fewer persons can contribute.
3. **Neutral dataset first, Lean as one view.** Useful without Lean. It makes two products to document and keep correct.

Option 1 gives the neutral records of option 3 as an internal step. That step is not a published product in this project.

Rejected before the list: citations from text patterns (low measured precision), and `native_decide` (the kernel does not check the result).

## Architecture Baseline

The directory is empty, so there is no architecture to trace. The pick above becomes the baseline.
The evidence for each entry is the Dutch repository, until this repository has its own files.

- Pattern: a one-way pipeline `fetch → adapter → records → generate → lake build → results → README` (evidence: `lean-dutch-law/tools/run-all.sh`, this document)
- Pattern: one hand-written Lean file holds all types and check functions; all other Lean files are generated and import only that file (evidence: `lean-dutch-law/NlLaw/Basic.lean`)
- Idiom: the law is plain data, faults are data, each check is a Boolean or list function, each theorem states an exact fault list and is proved by `decide +kernel` (evidence: `NlLaw/Basic.lean` header)
- Idiom: each relation carries the claimed position of its target in a balanced tree; the kernel looks up the position and compares, and never searches (evidence: `NlLaw/Basic.lean`, `T.at`, `hits`)
- Idiom: a target that the generator cannot find gets position `0`, which the lookup returns as `none`, so the relation lands in the proved fault list (evidence: `NlLaw/Basic.lean`, `T.at`)
- Idiom: core Lean 4 only; a source check in CI rejects `native_decide`, `sorry`, `axiom`, and Mathlib (evidence: `lean-dutch-law/tools/check_lean_source.py`)
- Idiom: Python uses the standard library only; the cache never downloads one URL two times (evidence: `lean-dutch-law/tools/fetch.py`)
- Reuse: README numbers come from a template and `results/counts.json` (evidence: `lean-dutch-law/tools/render_readme.py`, `tools/README.template.md`)
- Scaling: a new source is a new adapter module that emits the neutral records; the Lean schema, the generator, and the checks do not change (evidence: this document, "Layout")

## Design

### Layout

```
BeLaw.lean                 root, imports all generated modules
BeLaw/Basic.lean           hand-written: types and check functions
BeLaw/Index.lean           generated: tree of all document ids
BeLaw/D/                   generated: document data modules
BeLaw/C/                   generated: relation values and check theorems
tools/fetch.py             download with cache and rate limit
tools/sources/codex.py     adapter: Codex JSON → neutral records
tools/records.py           neutral record types, source-independent
tools/generate.py          records → Lean modules, results/
tools/render_readme.py     template + counts.json → README.md
tools/check_lean_source.py rejects forbidden Lean constructs
tools/run-all.sh           runs the full pipeline
tests/                     Python tests and JSON fixtures
cache/                     downloaded JSON, not in git
results/                   counts.json, fault lists, theorem list
```

### Neutral records

The adapter emits these. They carry no Codex-specific field name.

- **Document:** source name, source id, NUMAC, type, title, date, `federal`, `hasContent`, `inForce`.
- **Node:** source id, kind (`heading` or `article`), label as printed, parent, `live`.
- **DocRelation:** host document, relation type, target document id.
- **ArtRelation:** host document, host article version (empty if the host is the document), relation type, target document id, target article id, target article version id, target article number.
- Each relation record keeps the source `Id` of the relation. One source record seen from two sides is stored one time.
- An article node carries the ids of all its versions and the id of the version in force (empty if none).

`live` is true if the article has a version in force on the snapshot date.
A version is in force if `StartDatum` is empty or not after the snapshot date, and `EindDatum` is empty or after it.

### Lean schema (`BeLaw/Basic.lean`)

The schema follows `NlLaw/Basic.lean`: the tree `T`, the lookup `T.at`, and positions as heap codes.

- `Node`: `kind`, `label`, `sid` (source id), `parent`, `live`, `versions` (version ids), `cur` (version in force, `0` if none).
- `Doc`: `sid`, `numac`, `type`, `date`, `federal`, `hasContent`, `inForce`, `nodes : T Node`.
- `DocRel`: `rtype`, target `sid`, claimed position in the index.
- `ArtRel`: `rtype`, host version `sid` (`0` if the host is the document), target document `sid`, claimed index position, target `Doc`, article `sid`, version `sid`, article number, claimed node position.

All 40,010 documents go in the index, also those with `hasContent = false`.
A document without content has an empty node tree.

### What the kernel proves

For each block of relations, a theorem states the exact fault list of each check:

1. **Document target exists.** The target id of each `DocRel` is at its claimed position in the index.
2. **Article target exists.** The target article of each `ArtRel` is a node of the target document, with the stated source id, and the stated version id is in its `versions`.
3. **Article number agrees.** The label of that node agrees with the `ArtikelNummer` of the relation.
4. **Mirror, for `DocRel` only.** For each `DocRel` of a type that has an inverse, the target document carries the inverse relation back to the host.
   The pair `Wijzigt` and `Gewijzigd bij` is known. The builder finds the other pairs in the data and lists them in the README.
   The slice must first answer one question: are the two sides two source records, or one record with two views?
   If they are one record, the check proves nothing. The builder then drops check 4 and states that in the README.

Two classes are reported apart and are never added to the fault count:

- An `ArtRel` that resolves to an article with `live = false`.
- An `ArtRel` that resolves to a version that is not the version in force.
- A `DocRel` of a mirror type into a document with `hasContent = false` and no relation list.
- An `ArtRel` into a document with `hasContent = false`. The target cannot be checked.

Check 4 needs a lookup in the relation list of the target. It uses the same claimed-position idiom.
If check 4 costs too much kernel time at full size, the builder can ship checks 1 to 3 first and report that in the README.

### Proof of the checks

The generator computes each position and each expected fault list. The kernel checks them against the data.
Thus a generator bug cannot hide a fault: a wrong position gives `none`, and a wrong list fails the build.
A generator bug can still omit a relation from the data. Two guards cover that:

- `tools/check_counts.py` compares the number of relations in the cache with the number in the Lean modules and in `counts.json`.
- A fixture test seeds one fault of each class into a small data set and confirms that each one is in the proved list.

Each check also gets a point mutation test: change one position or one list entry in a generated fixture module, and `lake build` must fail.

### Download

- One request for each second is the default rate. The rate is a setting.
- Each response goes to `cache/` under a name made from the URL. A cached URL is never requested again.
- The download can stop and continue.
- The client sends a generic `User-Agent` with no personal data.
- An update run uses the `gewijzigdSinds` parameter to request only changed documents.
- The full download takes more than one day. The run records `BijgewerktTot` at the start and at the end.
  It then downloads again each document that changed between the two values. The snapshot date is the end value.

### Results

- `results/counts.json`: all numbers.
- `results/faults.csv.gz`: each failing relation, with class, host, and target.
- `results/theorems.csv.gz`: each theorem and its number of faults.
- The README states, near the top, that this is not an official version of the law, and links to `codex.vlaanderen.be`.

## Milestones

1. **Slice.** About 200 documents, proved end to end, with README numbers from `counts.json`.
   The slice is a fixed list of ids in the repository. A relation to a document outside the slice is counted apart, not as a fault.
   The slice also measures the true request rate and the kernel time for each relation.
2. **Full.** All documents. The download time and the build time go in the README.

Milestone 2 starts only after the open items below are closed.

## Method

- The repository has no Axon surface. Thus the work uses plain TDD: red, green, refactor.
- Python: tests run against JSON fixtures copied from true API responses. No test calls the network.
- Lean: the fixture test and the mutation test of "Proof of the checks".

## Calls made by the author, not decided by the owner

The owner picked the Vlaamse Codex as the first source and approach 1. The author made the calls below.

- Versions in force on the snapshot date only.
- No article text in Lean.
- All documents in the index, also those without content.
- Four checks, with the mirror check as optional at full size.
- A 200-document slice as the first milestone.
- Lean library name `BeLaw`. Code licence MIT, the same as the Dutch project.
- Python standard library only.
- One request for each second.
- An `ArtRel` keeps the version id, and an article node keeps its version ids. (From the builder check.)
- The mirror check covers `DocRel` only, and the slice decides if it stays. (From the builder check.)
- The repository stays on this machine until the owner decides to publish. Nothing is pushed before that.
- The owner, not the builder, writes to the Codex contact and decides if the licence is acceptable.

## Left to the builder

- The Lean toolchain version. Pin the current stable release in `lean-toolchain`.
- The size of a relation block for each theorem. The Dutch project uses 400.
- The split of documents over data modules.
- The method that selects the 200 slice ids.
- The Python test runner.
- The CI workflow files.

## Open items

1. **Data licence.** Find the licence of the Codex open data before a public release of the generated data.
   One web search on 2026-12-10 found the Flemish model licences for free reuse, but no page that names the licence of this API.
2. **Rate limit.** The API states no limit. Measure in milestone 1, and ask the Codex contact if the full run needs more than one request for each second.
3. **Relation types 3 and 4,** and the inverse pairs. Read them from the slice data.

## Decisions and interpretations

- "The same as lean-dutch-law, but for Belgium" is read as: the same method and the same honesty rules, applied to what the Belgian sources support. It is not read as: the same cross-reference result.
- "Belgian law" in the first release means the content of the Vlaamse Codex: Flemish law, and the federal texts that the Codex holds. The README must state this limit in its first paragraph.
- **Question:** must the full release contain the relations that have an article version as host?
  **Options:** (1) yes, in two passes; (2) no, document-level only; (3) yes, in one pass.
  **Pick:** 1. **Why:** the schema holds them from the start, and the slice measures the true cost before the long run. The owner started the autonomous run without an answer, so the recommended option applies.
- **Question:** how far does "finish it" go in one unattended run?
  **Pick:** the pipeline, the tests, and the slice proved end to end (milestone 1). The full download (milestone 2) needs more than 33 hours and has open items that only the owner can close. The run delivers the command for it and does not start it.
  **Why:** a download that outlives the session leaves a result that nobody verified.
- **Architecture pick:** the directory had no architecture. Options: the Dutch pipeline with adapters, a generator in Lean, a neutral dataset first. Pick: the Dutch pipeline with adapters, chosen by the owner.
- **Justel** is a separate project with its own design doc. It starts after this project is complete, as the owner asked.

### Interpretations

- The owner wants the data first and the proofs second, because the owner answered "Belgian law as Lean data" when asked for the reason.
- The owner accepts Flemish scope for the first release, because the owner picked the Vlaamse Codex as the first source.
- The owner wants Justel in the same repository and the same Lean schema, because the request was "continue with the justel part".
- The owner does not want a public release from this run. The autonomous mode forbids a push.


## Findings of the slice (2026-12-10)

Measured on the committed slice: 200 documents from seed 1018092, snapshot date 2026-12-09.

- **Result.** 4,037 relation views in 37 theorems. No relation points at a document or an article that does not exist. Kept apart: 1 target article without a version in force, 30 targets that are not the version in force, 52 article relations into a document outside the slice.
- **Kernel time.** `lake build` took 13 seconds for the slice on this machine.
- **Lean limit.** One term with 40,010 elements stops Lean with "maximum recursion depth". The generator splits each tree of more than 64 elements into separate definitions.
- **Download.** 2,176 requests in 2,227 seconds, about one second for each request. That is 81 requests for the document list, 3 for each document, and 2 for each article version in force of the 8 `deep` documents.
- **Mirror check: not built.** 369 relation ids were downloaded from both sides. Each one is the same source record with host and target exchanged, and the inverse type name (`Wijzigt`/`Gewijzigd bij`, `Heft op`/`Opgeheven bij`, `Zie ook`/`Zie ook`). No relation between two slice documents was seen from one side only. Thus an inverse check can never fail.
- **Relation types.** A type id has a meaning only together with the kind of the host and the kind of the target. The four relation calls use four separate id lists. `results/codex/counts.json` holds them under `relation_types`.
- **Versions.** The contents table of a document lists only the article versions in force. An older version is not in the data. Thus the check does not compare the version id with a version list; it reports a target that is not the version in force in its own class.
- **Article numbers.** The source prints one number as `10` in a contents table and as `10.` in a relation. The adapter drops one period at the end. A relation to an annex states no number and is not compared.
- **Views.** The data holds one view for each relation and host. Where both sides were downloaded, one source record is two views.

### Estimate for the full Codex

- Document level: 81 + 3 × 40,010 requests, about 120,000, about 34 hours at the measured rate.
- Article-hosted relations: the slice has 9,052 articles in force in 200 documents, about 45 for each document. If that mean holds for the about 24,000 documents with content, the pass needs about 2.2 million requests, about 25 days. The slice starts at a large energy decree, so the true mean is probably lower.
- Command: see `REPRODUCE.md`, "The full Codex". The owner must first close the open items.

## The full Codex run (2026-12-10)

The owner asked for the full Codex in the repository.

- **Scope.** All 40,010 indexed documents at document level: 81 + 3 × 40,010 requests, about 34 hours.
- **Ruling: no article-hosted pass for all documents.** It needs about 2.2 million requests, about 25 days.
  A relation is one record seen from both sides. If every document is downloaded, the document side
  shows each relation that has a document at one end. Only relations from an article to an article are
  not in the data. Cost if wrong: the article-to-article relations stay unchecked.
- **Ruling: the 8 `deep` documents of the slice stay `deep`.** Their replies are in the cache; they cost no request.
- **Ruling: the rate stays at one request for each second.** The API states no limit. A faster rate
  can block the project. Cost if wrong: the run takes about 34 hours, not fewer.
- **Command.** `python3 -m tools.make_slice --all --out cache/codex-full.json`, then
  `tools/run-all.sh cache/codex-full.json`. The cache makes a stopped run continue where it stopped.
