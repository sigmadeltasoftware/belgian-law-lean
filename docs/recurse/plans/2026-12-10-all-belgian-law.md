# All Belgian law Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use recurse:recurse-executing-plans. Recommended method: inline, because the three tasks share one adapter interface and the plan is short.

**Goal:** All 17,744 Justel acts of the `legalize-be` copy as Lean data in `BeLaw.Justel`, each resolvable citation proved by the kernel.

**Architecture:** One new adapter `tools/sources/legalize.py` writes a `Snapshot` with source `justel`; the existing generator, guards and README renderer do the rest.

**Tech Stack:** Python 3 standard library, Lean 4.36.0 core.

**Spec:** `docs/recurse/specs/2026-12-10-all-belgian-law-design.md`

## Global Constraints

- No request to `www.ejustice.just.fgov.be`. No network code in the adapter or its tests.
- Lean: core only; no `sorry`, `native_decide` or axiom; each theorem by `decide +kernel`.
- Generated numbers come from the scripts; no number in the README is typed by hand.
- Simplified Technical English in docs and commit messages.

## Architecture Baseline

Pattern `adapter → records → generate → Lean → guards`. Reuse `tools/records.py`,
`tools/generate.py` `write_all`, `tools/check_counts.py`, `tools/render_readme.py`.
The new adapter follows `tools/sources/justel.py` (same `ArtRelation` use: `host_ver` 0,
`rtype` 1, `rtype_name` = act kind, `ver` 0).

## Review Focus

- A label with letters or separators (`L1122-30`, `1:1`, `5.1`, `2/1`, `33bis`) must match the same label in a citation.
- A dossier sequence with letters (`B5`) must resolve, never crash.
- An amendment note that holds a Markdown link around the dossier number must count.
- A file without front matter or without a dossier number must stop the run with the file name.
- A note with no `art.` (`<L 02-07-1975, art. 4>` has no dossier number) must not count as a citation.

---

### Task 1: The Markdown adapter

**Files:** Create `tools/sources/legalize.py`, `tests/test_legalize.py`, `tests/fixtures/legalize/*.md`.

**Interfaces:**
- Produces: `norm_label(s: str) -> str`; `parse_file(text: str) -> (Document, dossier: str, notes: list[(kind, dossier, label)], tokens: int)`;
  `load(md_dir: Path, snapshot_date: str) -> Snapshot` (source `justel`); `LegalizeError`.

- [ ] Step 0: Invariant — each amendment-note dossier number gives exactly one relation, and a relation has a target `sid` only if an act of the data has that dossier number.
- [ ] Step 1: Write tests: front matter fields; article labels (`1er`→`1`, `33bis.`→`33bis`, `L1122-30`, `1:1`, `5.1`); citations with and without a Markdown link, with `Inséré par`/`Abrogé par`, with `art. 2 et 6` (first only); letter sequence `B5`; the old form without dossier number is ignored; duplicate labels counted; missing front matter raises with the file name; `load` resolves targets and counts not-fetched; `source_art_rels` equals the number of notes.
- [ ] Step 2: Run `python3 -m unittest tests.test_legalize` — Expected: FAIL (module missing).
- [ ] Step 3: Implement.
- [ ] Step 4: Run — Expected: PASS. Point-mutate the `1er` rule and the target resolution; each must fail a test.
- [ ] Step 5: Commit.

### Task 2: Pipeline and README

**Files:** Modify `tools/sources/legalize.py` (`main`), `tools/run-all.sh`, `tools/README.template.md`, `tools/render_readme.py` if needed, `tools/generate.py` (`counts["source_commit"]` if given), `REPRODUCE.md`; test in `tests/test_guards.py`.

- [ ] Step 1: Test: the template renders with Justel counts and states the omitted amending articles; `counts.json` holds `source_commit`.
- [ ] Step 2–4: RED, implement, GREEN.
- [ ] Step 5: Commit.

### Task 3: Full run

- [ ] Run `tools/run-all.sh` with the copy (Codex stays the slice until its download ends). Expected: build green, `check_counts justel` green.
- [ ] Read five rows of each Justel class by hand against the Markdown files.
- [ ] Commit the generated data, results and README.
