# Belgian law coverage handover

Baseline on 16 December 2026 is local commit `9d5a4e6`. The branch was 147 commits ahead of `origin/main` when this handover was written. Preserve the local history when transferring the work.

## Verified state

- All 14,984 recovered amendment relations in the original Justel audit have a verified provision target. All 7,714 Wallex listings in the frozen inventory have a local search record.
- Local search was last verified at 434,169 records. Its legislation and Gazette notice vectors cover 49,032 distinct passages across 4,957 records.
- The latest imports added `REFLEX19420` from the original Gazette scan, with four article headings and Dutch summaries, `REFLEX54872` from the official Gazette fallback, with two article headings and French summaries, `REFLEX43915` as a Gazette notice for the 1967 postal uniform allowance, six economic-sector consultation notices from the 20 October 1987 Gazette, and seven pilotage-personnel notices from the 24 November 1976 Gazette. All seventeen resolve by exact identifier. The 67 focused Python tests passed.
- The card for `20082` describes the order of 10 August 1988 creating the Pedagogical Council of State Education at Gazette page 13836, but its linked PDF contains the order of 22 September 1988 designating the council's members at pages 13838–13839. The official Gazette pages 13836–13837 verify the described order with 13 articles. The inventory keeps it as `source-pdf-conflict`, outside the imported corpus.
- The local SQLite database, vectors and source cache are needed to reproduce those checks. This machine had about 17 GiB free when the handover was written. Prefer incremental indexing.

[Coverage audit](legal-coverage.md) · [Local search reproduction](../REPRODUCE.md#local-search-index)

## What still needs to happen

1. **Resolve the 684 unmatched historical Chrono entries.** Start with `unmatched-archive-locator` rows in the [historical inventory](../results/coverage/reflex-chrono-pre-1994-inventory.csv.gz). They comprise 352 royal decrees, 307 federal ministerial decrees and 25 Walloon orders. `19420`, `54872`, `43915`, the six 1987 economic-sector notices and the seven 1976 pilotage notices are imported; `20082` is recorded as `source-pdf-conflict`. All eighteen left the unmatched class. Treat scratch files as leads and confirm the printed title, adoption date, edition, page and article boundaries before importing.
2. **Work through the other historical exceptions.** The same inventory has 4,618 entries with an archive locator and no confirmed title match, 469 with incomplete locators, and 35 with multiple or conflicting identities. Compare the official publication metadata and the actual text before assigning a match. Keep unresolved conflicts visible with their evidence.
3. **Establish nationwide coverage.** Obtain an authoritative record-level inventory for the relevant Justel and Gazette collections, including publication identifiers and the treatment of translations, versions and grouped notices. Compare that baseline with the local federal, regional and community holdings. Check the original source scope for Brussels and the German-speaking Community as well as Wallonia and Flanders. The historical Chrono queue covers a selected corpus and cannot establish the national total. [Coverage limits](legal-coverage.md)
4. **Verify the final corpus and live search.** Confirm every audit disposition against its source, rerun citation and index checks, and verify exact lookup plus representative semantic queries for legislation and rulings. Record the inventory date, scope and any exceptions that still require evidence.

## How to land an evidence batch

- Match on the adoption date, Gazette edition, printed page and title or distinctive text. For an existing Wallex record, verify its exact search key and write the crosswalk to the historical inventory. Use the existing record for search.
- For a genuinely missing publication, add the reviewed record to [official-publications.json](../data/official-publications.json), update the inventory disposition and pin the source bytes in [search-inputs.sha256](../results/coverage/search-inputs.sha256). Assign a NUMAC only when verified. A verified Chrono identifier can serve as the lookup key. Record article headings only when the signed text supports them. Mark summaries and Gazette notices as such.
- When the Council of State PDF is absent or defective, a Chrono record may use the official Gazette scan. The card must name the same record, and the scan edition and printed page must match the card. Pin both the card and the official Gazette PDF. The reader validates the card and scan checksums and the consecutive article headings; `REFLEX54872` is the first such record.
- From the repository root, regenerate the affected corpus and validate the changes. Use `python3 -m tools.sources.refli`, `python3 -m tools.check_counts refli .`, `python3 -m tools.check_counts justel .`, and `python3 -m tools.render_readme .`. Run `python3 -m unittest tests.test_search tests.test_refli tests.test_iterata` and `git diff --check`.
- Use the existing search environment and the incremental workflow in [REPRODUCE.md](../REPRODUCE.md#local-search-index). For new publications, use `append-publications`, then refresh title and legislation vectors with `embed` and `embed-legislation` as applicable. Verify that the exact query returns the intended identifier, date, source and excerpt. Update [the coverage audit](legal-coverage.md) from measured results.
