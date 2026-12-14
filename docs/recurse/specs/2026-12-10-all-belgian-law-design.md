# All Belgian law as Lean data — design

Date: 2026-12-10. Mode: `to-completion`. Builds on
`docs/recurse/specs/2026-12-10-belgian-law-lean-design.md` and `…-justel-design.md`.

## Intent

The owner asked: "Don't stop until the whole Belgian law is lean formalized in here."
The repository already holds the method: law as plain data, relations with claimed positions,
fault lists that the Lean kernel proves exact. It holds a Codex slice, and a Justel sample of
two acts. The full Codex download runs now (about 34 hours).

This design adds every Belgian legislator that a lawful source makes available.

## Interpretations

- "The whole Belgian law" means the legislation of all Belgian legislators: the federal state,
  the three regions, and the three communities. It does not mean case law.
- "Lean formalized" means the method of this repository: each act as Lean data, each
  machine-readable reference checked by the kernel. It does not mean the meaning of each rule.
- The owner wants the data in the local repository. Publication stays the owner's decision.
- A source that forbids automated download stays out, also when that leaves a gap. The owner
  wants a result that the owner can publish.

## Sources

| Legislator | Primary legislation | Secondary legislation | Source used |
|---|---|---|---|
| Flemish Community and Region | decrees | orders of the government | Vlaamse Codex API (running) |
| Federal state | Constitution, laws | royal and ministerial decrees | `legalize-be` (primary only) |
| Walloon Region | decrees | orders of the government | `legalize-be` (primary only) |
| French Community | decrees | orders of the government | `legalize-be` (primary only) |
| Brussels-Capital Region | ordinances | orders of the government | `legalize-be` (primary only) |
| German-speaking Community | decrees | orders of the government | `legalize-be` (primary only) |

`legalize-be` (https://github.com/legalize-dev/legalize-be) is a public Git repository. It holds
17,744 consolidated acts from Justel in French, as Markdown with YAML front matter: the
Constitution, laws since 1831, decrees since 1972, ordinances since 1989. It states the data
licence "Licence ouverte / open data fédéral belge (CC0 par défaut)". A clone of a public
GitHub repository does not touch the Justel site.

Measured on commit `8092d73` (2026-12-09): 355,259 article headings, 140,563 amendment notes
with a dossier number and an article. 122,420 resolve to an act and an article of the data.
11,869 cite an act that is not in the data: 5,375 of them cite a royal decree.

Secondary legislation:
- Federal royal and ministerial decrees are only in Justel. Justel forbids automated download.
  This is a gap; it needs a permission of FPS Justice.
- Walloon and French Community orders are in Wallex and Gallilex. Gallilex permits act pages
  with a 10-second delay; Wallex has no `robots.txt`. They are a later phase, out of this design.
  Correction (2026-12-14): Gallilex is now in the data. See "Findings of the run".

## Approaches

1. **Read the `legalize-be` Markdown as a new Justel reader (picked).** One adapter, all
   primary legislation of all legislators, no request to Justel. Cost: a third party made the
   copy; the README must name it and its commit.
2. **Download Justel with permission.** It gives everything, also secondary legislation.
   Cost: it needs a permission that only the owner can ask for. It stays the path for the gap.
3. **Read each regional database (Wallex, Gallilex, Brussels, Ostbelgien).** It gives the
   secondary regional legislation. Cost: four HTML scrapers; Ostbelgien answers with a
   Cloudflare challenge. It is the later phase.

## Architecture Baseline

The project pattern stays: `source adapter → neutral records → generator → Lean → guards`.

- Neutral records: `tools/records.py` (`Document`, `Node`, `ArtRelation`, `Snapshot`).
- Generator: `tools/generate.py` `write_all`; it writes `BeLaw/<Source>/` and `results/<source>/`.
- Guards: `tools/check_lean_source.py`, `tools/check_counts.py`.
- The Justel HTML adapter `tools/sources/justel.py` gives the semantics of a citation:
  `<W 2014-05-05/11, art. 87, …>` cites article 87 of the act with that dossier number.
- New: `tools/sources/legalize.py`, an adapter that reads the Markdown copy. It writes the
  source `justel`, because the content is the Justel content.

## Design

- **Document.** One for each file. `sid` = the NUMAC (the file name). Dossier numbers can
  contain letters (`2025-12-19/B5`), so they cannot be a number in Lean.
  `type` = `rank`; `federal` = rank `loi` or `constitution`; `in_force` = `status: "in_force"`;
  `date` = the date of the dossier number.
- **Nodes.** Articles only, flat (`parent` 0), in file order. The article order in the files is
  not the order of the act, so a heading tree is not built. If a label occurs two times in one
  act, the first one counts, and `results/justel/counts.json` states the number of repeats.
- **Article label.** One function for headings and citations: the text before a comma, with a
  period at the end removed, and `1er` → `1`.
- **Citation.** A dossier number inside an amendment note `<…>` after an act kind
  (`L`, `DCFL`, `DRW`, `ORD`, `AR`, …), then `art.` and a label. One relation for each note;
  if a note lists more articles (`art. 2 et 6`), the relation takes the first one.
- **Target.** The act whose front matter has that dossier number. If no act has it, the
  relation is counted as "target not fetched" and is not in Lean.
- **Source total.** `source_art_rels` = the number of dossier numbers inside amendment notes,
  counted with a separate pattern. `tools/check_counts.py` compares it with the relations.
- **Fault classes.** `art_faults` lists the citations into an act of the data whose article is
  not in its text. Justel leaves out the amending articles of an amending act, so most entries
  are not errors. The README says this for the Justel source.
- **Pipeline.** `tools/run-all.sh` reads `cache/legalize-be` if it exists; else the saved HTML
  pages in `justel-html/`, as now. `counts.json` records the commit of the copy.

## Goals, non-goals, anti-goals

- Goal: all 17,744 acts as Lean data, with each resolvable citation proved by the kernel.
- Non-goal: the text of the articles in Lean. Non-goal: a link between a Codex act and the
  same act in Justel.
- Anti-goal: a request to the Justel site. Anti-goal: a fault count that hides the omitted
  amending articles.

## Decisions and interpretations

- Q: Which source for federal and non-Flemish law? Options: the copy, Justel with permission,
  regional databases. Pick: the copy — it is the only one available now without a permission.
- Q: Which source id? Options: `justel`, `legalize`. Pick: `justel` — the legal source is
  Justel; the README names the copy. The two-page HTML sample is replaced in the results.
- Q: Headings? Pick: none — the file order is not the act order; a wrong tree is worse than none.
- Q: A note with more articles? Pick: the first article — this keeps one relation for each
  dossier number, so the source total stays independent.
- Q: Secondary legislation? Pick: out of this design; recorded as a gap and a later phase.

## Findings of the run (2026-12-10)

- **Justel copy.** 17,744 acts and 355,061 articles are in Lean. The kernel checks 134,736
  citations in 2,022 theorems; a clean `lake build` of the repository took 258 seconds.
  1,616 citations are in "no such article". Five of them were read by hand: each target is an
  amending act whose copy holds only a few articles. Some acts in the copy look short for their
  kind, so the copy itself can lack articles.
- **Real note forms.** The copy has forms that the first pattern did not know: a second citation
  in parentheses, the reversed form `disposition modificative de l'art. 12 de L …`, `%%…%%`
  around the number, `AR 80 1967-11-10/36`, `insertion d'un article … dans L …`. With these,
  1,192 of 150,873 dossier numbers in notes are not an article citation. They name an act only.
- **Scale.** A synthetic Codex of full size (1,000,250 nodes, 900,000 relations, 6,000
  theorems, 129 MB of Lean) builds in 871 seconds in 4,610 jobs.
- **Ruling: Wallex is not added in this run.** Its act pages have stable numbers
  (`/contents/acts/<n>.html`), but no public list. The year listing of its ELI redirects to a
  search page whose results come from an internal endpoint that returns an empty reply to a
  plain request. A list by number needs about 130,000 requests: 26 of 30 sampled numbers were
  404. Its pages state the NUMAC, not the dossier number, so a citation of a Walloon order
  cannot resolve to a Wallex act without a guess. Cost if wrong: the Walloon orders stay out.
  The next step is a request to the Walloon public service for an export, under the open data
  decree of 24 November 2022.
- **Gallilex** (French Community orders) permits act pages with a 10-second delay. The first
  probe found no list of acts. Correction (2026-12-14): its sitemap is a list of 42,585 documents.
  This run downloaded all 27,765 normative texts (2026-12-10 to 2026-12-14) and added their
  document relations to Lean (`tools/sources/gallilex.py`). The text is a PDF, so the articles
  are not in Lean. The circulars and the acts of delegation are in the index without data.
- **Gaps that need a permission:** federal royal and ministerial decrees, and the orders of the
  Brussels and German-speaking governments, are only in Justel. The German-speaking portal
  answers with a Cloudflare challenge.
- **Ruling: the work continues on local `main`.** The earlier run merged its branch into local
  `main`; nothing is pushed. Cost if wrong: none; the owner pushes.
