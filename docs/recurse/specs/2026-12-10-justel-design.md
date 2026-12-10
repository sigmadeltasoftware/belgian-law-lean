# Justel as a second source: design

Date: 2026-12-10. Status: approved by the autonomous run (`recurse-to-completion`). The owner did not read the text.

## Intent

The owner asked: "continue with the justel part when done".
Justel is the consolidated federal legislation of Belgium (`ejustice.just.fgov.be`).
This project adds Justel as a second source to `belgian-law-lean`, in the same Lean schema as the Vlaamse Codex.

## The blocker that shapes this design

`https://www.ejustice.just.fgov.be/robots.txt` disallows `/eli/`, `/cgi_loi/`, and `/mopdf/` for all automated clients.
Those are the paths of each Justel act, each list of acts, and each Staatsblad PDF.
The site owner thus refuses automated download. This project obeys that.

- The run downloaded 7 Justel pages before it read `robots.txt`: the Strafwetboek (one time in the first conversation), then two list pages, the act 2014-05-05/11 two times, and `robots.txt`. No further Justel request was made.
- One web search found no open data set and no bulk download of Justel.
- Thus this project contains **no Justel downloader**. The adapter reads HTML files that a person saved to a local directory.

A full Justel data set needs one of these, and only the owner can get it:

1. A written permission of FPS Justice (Belgisch Staatsblad, Justel service) for an automated download.
2. An official open data set of the consolidated federal legislation.

## Goals

1. An adapter `tools/sources/justel.py` converts saved Justel pages to the neutral records of `tools/records.py`.
2. The Lean schema, the generator, and the guards do not change.
3. The kernel proves, for each amendment note whose target act is in the local directory, that the cited article exists in that act.
4. A sample of two acts is proved end to end, and the README reports it apart from the Codex numbers.

## Non-goals

- A downloader, a crawler, or a list of all federal acts.
- French and German versions. The adapter reads the Dutch page. The page format is the same for French, so a later change is small.
- Citations in the text of an article ("artikel 71 van het Strafwetboek"). They are not tagged.
- History. A Justel page is the text as it stands on the day the page was saved.

## Anti-goals

- Code in this repository that requests a path that `robots.txt` disallows.
- A README that presents two acts as "federal law".
- A fault count that includes notes whose target act is not in the directory.

## What a Justel page contains (measured on two pages)

| Part | Markup | Example |
|---|---|---|
| Dossier number | `Dossiernummer : 2014050511` in the breadcrumb, `2014-05-05/11` in the metadata | the id that amendment notes use |
| NUMAC | `<strong>Nummer: </strong>2014009316` | the id that ELI uses |
| ELI | one link `https://www.ejustice.just.fgov.be/eli/wet/2014/05/05/2014009316/justel` | gives type (`wet`) and date |
| Heading | `<A NAME='LNK0025' HREF='#LNKR0025'>HOOFDSTUK VIII.</A> - TITLE<BR>` | the `LNKR` copy in the contents table is not used |
| Article | `<A NAME='Art.70' HREF='#Art.69'>Art.</A> <A HREF='#Art.71'> 70</A>.` | labels such as `7bis`, `130/1` occur |
| Amendment note, old form | `&lt;W 2003-08-05/32, art. 3, 044; <b> Inwerkingtreding : </b> 07-08-2003&gt;` | plain text |
| Amendment note, new form | `(1)&lt;W <A HREF=…cn_search=2014050511 …>2014-05-05/11</A>, art. 87, 109; Inwerkingtreding : 01-01-2016&gt;` | with a link; also copied in `title='…'` attributes |
| Repeal in the title | `(Opgeheven door 2026-03-03/04, art. 129,4°; Inwerkingtreding : 01-09-2026)` | |

The page is ISO-8859-1. The Strafwetboek page has 606 notes: 604 `W`, 1 `L`, 1 `KB`.

A note `<W 2014-05-05/11, art. 87, …>` cites the act with dossier number `2014050511` and its article `87`.
This is the only machine-readable reference in a Justel page. It is the relation that this project checks.

## Approaches

1. **Local files, no network code. (Picked.)** The adapter reads `*.html` from a directory. The owner fills the directory by hand, or with a permission.
   Trade-off: the sample is small. The code is complete and tested, and it breaks no rule of the site.
2. **A downloader behind a flag** (`--i-have-permission`). The code exists for the day a permission arrives.
   Trade-off: it puts code in the repository that breaks `robots.txt` when a person sets one flag. Rejected: an anti-goal.
3. **Federal texts from the Vlaamse Codex only.** The Codex holds federal acts (`IsFederaal`).
   Trade-off: no new adapter, but no Justel, and many federal acts in the Codex have no content. Rejected: it is not what the owner asked.

## Architecture Baseline

- Pattern: one-way pipeline `source files → adapter → records → generate → lake build → results → README` (evidence: `tools/run-all.sh`)
- Pattern: `BeLaw/Basic.lean` is hand-written; generated files import only the package (evidence: `BeLaw/Basic.lean`, `tools/check_lean_source.py`)
- Reuse: an adapter emits `Document`, `Node`, `ArtRelation`, `Snapshot` (evidence: `tools/records.py`, `tools/sources/codex.py`)
- Reuse: `generate.write_all(snap, out, results)` writes `BeLaw/<Source>/` and `results/<source>/` (evidence: `tools/generate.py`, `source_dir`)
- Reuse: `check_counts.problems(root, results, source)` and `check_lean_source.problems(root)` (evidence: `tools/check_counts.py`)
- Idiom: an article relation whose target is in the index without data is not emitted and is counted as `art_rels_target_not_fetched` (evidence: `tools/generate.py`, `emitted_art_rels`)
- Idiom: tests use fixtures reduced from true pages, with the article text removed (evidence: `tests/fixtures/codex/`)
- Scaling: a new source is a new module in `tools/sources/` (evidence: `tools/sources/codex.py`)

## Design

### Records

- **Document:** `source = "justel"`, `sid` = dossier number as an integer (`2014050511`), `numac`, `type` from the ELI path, `date` from the ELI path, `federal = true`, `has_content = true`.
  `in_force` is false only if the title holds `Opgeheven door … Inwerkingtreding : DD-MM-YYYY` with a date on or before the snapshot date.
- **Node:** headings and articles in page order. Justel has no id for a part, so `sid` is the position in the document, from 1. `label` of an article is its number (`70`, `7bis`, `130/1`). `label` of a heading is the heading text.
  `live = true`, `versions = ()`, `cur = 0`. Justel gives no version data.
- **ArtRelation:** one for each amendment note. `host` = the act that holds the note, `target` = the dossier number in the note, `nr` = the article in the note, `rtype = 1`, `rtype_name` = the act kind (`W`, `KB`, `L`, …), `ver = 0`, `host_ver = 0`.
  `art` = the `sid` of the article with label `nr` in the target act, or `0` if the target act is in the directory and has no such article.
  `rid` = a counter from 1, in the order of sorted dossier numbers and page order. Justel has no relation id.
- **DocRelation:** none. A dossier number cannot be checked without a list of all acts.
- **Snapshot:** `index` = the dossier numbers of the acts in the directory and of each act that a note cites. `date` = the `--date` argument (the day the pages were saved).

A note that the page shows two times (in a `title` attribute and in the footnote) is one relation.
The adapter reads notes from the visible text only: the old inline form, and the footnote form after `----------`.

### What the kernel proves

For a note whose target act is in the directory:

- `artFaults`: the target act has no article with that number.
- `artNrFaults`: stays empty by construction; the kernel still compares the label at the claimed position.

A note whose target act is not in the directory is not in Lean. It is counted as `art_rels_target_not_fetched`.

### Limits that the README must state

- A note cites the article of the amending act **as that act was enacted**. Justel shows the amending act as it stands today. If the article was renumbered or removed later, the note is reported as a fault and it is not an error in the law.
- The sample is two acts. It shows the method. It says nothing about federal law as a whole.
- Justel is not an official version of the law.

### Command

```
python3 -m tools.sources.justel --html-dir justel-html --date 2026-12-10 --out . --results results/justel
```

`justel-html/` is in `.gitignore`. The command reads files only.

### README

The template gets one section "Justel sample", filled from `results/justel/counts.json` with the key prefix `justel_`.
`tools/run-all.sh` runs the Justel step only if `justel-html/` exists.

## The sample

The two acts that the run already holds:

- `1867060801`: Strafwetboek of 8 June 1867 (606 notes).
- `2014050511`: wet van 5 mei 2014 betreffende de internering (cited by the Strafwetboek, article 71, as `art. 87`).

The saved pages go in `justel-html/` on this machine. They are not committed.
The test fixtures are small parts of these pages with the article text removed. They are committed.
The generated Lean data of the sample (structure and notes, no text) is committed.

## Left to the builder

- The regular expressions.
- The size of the fixtures.

## Open items for the owner

1. Ask FPS Justice for a permission, or for an open data set. Without it, Justel stays a sample.
2. Decide if the two sample pages, downloaded before the run read `robots.txt`, can stay as the source of the committed sample data.

## Decisions and interpretations

- **Question:** can the run download Justel? **Pick:** no. **Why:** `robots.txt` disallows the paths. This is a deliberate decision of the site owner.
- **Question:** build a downloader behind a flag? **Options:** yes, no. **Pick:** no. **Why:** see approach 2.
- **Question:** use the two pages that the run already holds? **Options:** use them, delete them and deliver a parser with synthetic fixtures only. **Pick:** use them, and report it to the owner as open item 2. **Why:** the law text has no copyright, the pages are public, and a parser tested only on invented markup is not verified against the true format. **Cost if wrong:** the owner deletes `justel-html/`, `BeLaw/Justel/`, `results/justel/`, and `tests/fixtures/justel/`.
- **Size:** a small project. It reuses the generator and the guards. The builder check ran on the first project; this design gets the Recurse loop and the final review only, because the autonomous mode treats the design as approved.

### Interpretations

- "The justel part" means: the same Lean data for federal law, from Justel. The owner named Justel in the first design round as the second source.
- The owner prefers a small, honest result over a large result that breaks a rule of the site. The first design doc lists "the download puts a heavy load on the API" as an anti-goal.
