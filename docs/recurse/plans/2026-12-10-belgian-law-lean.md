# Belgian Law as Lean Data (Vlaamse Codex) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use recurse:recurse-executing-plans (recommended) to implement this plan task-by-task, or recurse:recurse-subagent-driven-development only if your human partner asked for subagent-driven execution. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn a slice of the Vlaamse Codex into Lean 4 data, and let the Lean kernel prove the exact fault lists of its relations.

**Architecture:** A one-way pipeline: `fetch → adapter → records → generate → lake build → results → README`. One hand-written Lean file holds the types and checks. All other Lean files are generated.

**Tech Stack:** Lean 4 (core only, via `elan`), Python 3 standard library, `unittest`.

**Spec:** `docs/recurse/specs/2026-12-10-belgian-law-lean-design.md`

**Execution method:** inline, with `recurse:recurse-executing-plans`. Reason: each task uses the interfaces of the task before it, and the autonomous mode sets inline as the default.

**Recurse pass (finished plan):** The index now always holds all document ids, because the list call costs 81 requests. This removes the "outside the slice" class for `DocRel`. Rejected a second lake package for tests: a second `lean_lib` in the same package is sufficient.
**Failure modes (finished plan):** Article-hosted relations of old versions made the slice download too long; the plan downloads them for versions in force only, which agrees with the non-goal "no history". Added tests for an empty tree, a stale cache, and an HTTP error page with status 200.

## Global Constraints

- Core Lean 4 only. No Mathlib, no `native_decide`, no `sorry`, no `axiom`.
- Each theorem states an exact fault list and is proved by `decide +kernel`.
- Python standard library only. No test calls the network.
- Default rate: one request for each second. A cached URL is never requested again.
- The `User-Agent` is `belgian-law-lean/0.1 (research)`. It holds no personal data.
- Article text does not go in Lean.
- No number in the README is typed by hand.
- Nothing is pushed.
- Commit messages and docs follow Simplified Technical English.

## Architecture Baseline

- Pattern: one-way pipeline `fetch → adapter → records → generate → lake build → results → README` (evidence: spec, "Layout")
- Pattern: `BeLaw/Basic.lean` is hand-written; generated files import only it (evidence: `lean-dutch-law/NlLaw/Basic.lean`)
- Idiom: faults are data; each theorem is an exact fault list by `decide +kernel` (evidence: `NlLaw/Basic.lean` header)
- Idiom: each relation carries the claimed heap code of its target in a balanced tree; code `0` means "not found" (evidence: `NlLaw/Basic.lean`, `T.at`)
- Idiom: Python standard library only; cache by URL (evidence: `lean-dutch-law/tools/fetch.py`)
- Reuse: README from a template and `results/counts.json` (evidence: `lean-dutch-law/tools/render_readme.py`)
- Scaling: a new source is a new module in `tools/sources/` that emits `tools/records.py` types (evidence: spec, "Layout")

## Review Focus

1. A document with no structure (`Inhoudstafel.Items = []`) must give an empty tree and no crash. (Task 3, Task 4)
2. An API reply with status 200 and an HTML error body, or status 404, must not enter the cache as data. (Task 2)
3. A title or label with `"`, `\`, or a line break must give valid Lean. (Task 4)
4. A relation whose target id is not in the index must land in the proved fault list, not vanish. (Task 1, Task 4)
5. A download that stops in the middle must continue without a second request for a cached URL. (Task 2)

---

### Task 1: Lean core and hand-written fixture

**Files:**
- Create: `lean-toolchain`, `lakefile.toml`, `BeLaw.lean`, `BeLaw/Basic.lean`, `BeLawTest/Hand.lean`, `tests/test_lean_core.py`, `tests/leanutil.py`

**Interfaces (Produces), all in `namespace BeLaw`:**

```lean
inductive T (α : Type) | leaf | node : T α → α → T α → T α
def T.at : T α → Nat → Option α   -- root = 1; lowest bit first: even = left, odd = right; 0 = none
structure Node where kind : String; label : String; sid : Nat; parent : Nat; live : Bool; versions : List Nat; cur : Nat
structure Doc where sid : Nat; numac : Nat; type : String; date : String; federal : Bool; hasContent : Bool; inForce : Bool; nodes : T Node
structure DocRel where rid : Nat; rtype : Nat; tgt : Nat; ipos : Nat
structure ArtRel where rid : Nat; rtype : Nat; hostVer : Nat; tgt : Nat; ipos : Nat; doc : Doc; art : Nat; ver : Nat; nr : String; pos : Nat
def docFaults    (index : T Nat) : List DocRel → List Nat  -- rid: target not at ipos in the index
def artDocFaults (index : T Nat) : List ArtRel → List Nat  -- rid: target document not in the index, or doc.sid ≠ tgt
def artNoContent (index : T Nat) : List ArtRel → List Nat  -- rid: document ok, hasContent = false
def artFaults    (index : T Nat) : List ArtRel → List Nat  -- rid: document ok with content; no article node with sid = art at pos, or ver ∉ versions
def artNrFaults  (index : T Nat) : List ArtRel → List Nat  -- rid: node found, label ≠ nr
def artNotLive   (index : T Nat) : List ArtRel → List Nat  -- rid: node found, live = false
def artOldVer    (index : T Nat) : List ArtRel → List Nat  -- rid: node found, live, ver ≠ cur
```

`kind` is `"heading"` or `"article"`. `tests/leanutil.py` produces `lake_build(target: str, cwd: Path) -> subprocess.CompletedProcess` and `LAKE` (path to `lake`, from `~/.elan/bin`).

- [ ] **Step 0: Invariant.** Each relation with a wrong or absent target is in exactly one proved list; a relation with a correct target is in none of the fault lists.
- [ ] **Step 1:** Install `elan` (default toolchain: stable). Pin the installed stable version in `lean-toolchain`. `lakefile.toml`: package `belgian-law-lean`, `lean_lib` `BeLaw` (default target) and `lean_lib` `BeLawTest`.
- [ ] **Step 2: Failing test.** `BeLawTest/Hand.lean`: an index of 3 ids, 2 documents (one with 4 nodes, one with `hasContent = false`), and relation lists that seed one case of each class plus one correct relation. One theorem for each function, each with the exact expected list, by `decide +kernel`. Add a theorem that `T.at` on `.leaf` and on code `0` returns `none`. `tests/test_lean_core.py::test_hand_fixture_builds` runs `lake build BeLawTest` and expects exit code 0. Run it; it fails because `BeLaw/Basic.lean` does not exist.
- [ ] **Step 3:** Write `BeLaw/Basic.lean`.
- [ ] **Step 4:** `python3 -m unittest tests.test_lean_core -v` passes.
- [ ] **Step 5: Mutation.** `test_mutations_fail`: copy the package to a temporary directory; for each of 3 mutations of `Hand.lean` (one position changed, one entry removed from a fault list, one entry added), `lake build BeLawTest` must exit non-zero. Also mutate `Basic.lean` one time by hand (drop the `ver ∈ versions` condition), confirm that `test_hand_fixture_builds` fails, and restore.
- [ ] **Step 6:** Commit.

### Task 2: Download with cache

**Files:**
- Create: `tools/__init__.py`, `tools/fetch.py`, `tests/test_fetch.py`

**Interfaces (Produces):**

```python
class Fetcher:
    def __init__(self, cache_dir: Path, min_interval: float = 1.0, opener=None, sleep=time.sleep, clock=time.monotonic): ...
    def get_json(self, url: str) -> object      # cache hit: no request. Raises FetchError.
    requests_made: int
class FetchError(Exception): ...
def cache_path(cache_dir: Path, url: str) -> Path   # sha256 of the URL, two-level directory, ".json"
```

A reply enters the cache only if the status is 200 and the body parses as JSON. The cache write is atomic (write a temporary file, then rename). A 404 raises `FetchError` and writes nothing. A 5xx or a timeout is tried 3 times with a wait of 5, 15, 45 seconds.

- [ ] **Step 0: Invariant.** The cache holds only valid JSON from status 200, and one URL causes at most one successful request.
- [ ] **Step 1: Failing tests** with a fake opener: `test_second_get_uses_cache`, `test_rate_limit_waits` (two URLs, fake clock; the sleep total is at least `min_interval`), `test_html_error_body_is_not_cached` (Review Focus 2), `test_404_raises_and_caches_nothing`, `test_retries_on_500_then_succeeds`, `test_resume_after_stop` (a new `Fetcher` on the same directory makes 0 requests; Review Focus 5), `test_user_agent_has_no_personal_data` (exact string).
- [ ] **Step 2:** Run; they fail.
- [ ] **Step 3:** Implement with `urllib.request`.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5: Mutation.** Remove the JSON parse before the cache write; `test_html_error_body_is_not_cached` must fail. Restore.
- [ ] **Step 6:** Commit.

### Task 3: Neutral records and the Codex adapter

**Files:**
- Create: `tools/records.py`, `tools/sources/__init__.py`, `tools/sources/codex.py`, `tests/test_codex.py`, `tests/fixtures/codex/*.json`

**Interfaces:**
- Consumes: `Fetcher.get_json`.
- Produces:

```python
# tools/records.py  (frozen dataclasses)
Node(sid: int, kind: str, label: str, parent: int, live: bool, versions: tuple[int, ...], cur: int)   # parent: index+1 in Document.nodes, 0 = document
Document(source: str, sid: int, numac: int, type: str, title: str, date: str, federal: bool, has_content: bool, in_force: bool, nodes: tuple[Node, ...])
DocRelation(rid: int, host: int, rtype: int, rtype_name: str, target: int)
ArtRelation(rid: int, host: int, host_ver: int, rtype: int, rtype_name: str, target: int, art: int, ver: int, nr: str)
Snapshot(source: str, date: str, index: tuple[int, ...], documents: tuple[Document, ...], doc_rels: tuple[DocRelation, ...], art_rels: tuple[ArtRelation, ...], not_fetched: int)

# tools/sources/codex.py
BASE = "https://codex.opendata.api.vlaanderen.be/api"
def list_ids(f: Fetcher) -> list[dict]                      # all pages of /WetgevingDocument?take=500&skip=N; keys Id, HeeftInhoud
def parse_document(full: dict, snapshot_date: str) -> Document
def parse_doc_rels(host: int, payload: dict) -> list[DocRelation]
def parse_art_rels(host: int, host_ver: int, payload: dict) -> list[ArtRelation]
def in_force(start: str | None, end: str | None, snapshot_date: str) -> bool
def load(f: Fetcher, doc_ids: list[int], deep_ids: list[int]) -> Snapshot
```

`load` requests, for each id in `doc_ids`: `VolledigDocument`, `DocumentRelaties?take=500` (all pages), `ArtikelversieRelaties?take=500` (all pages). For each id in `deep_ids`, and each article version in force, it also requests `WetgevingArtikelVersie/{id}/DocumentRelaties` and `.../ArtikelversieRelaties`. A relation `Id` seen two times is stored one time. A relation whose host is an article version, seen from the document side of its target, is not stored as a new relation. `snapshot_date` is `/WetgevingDocument/BijgewerktTot`. `index` holds all ids of `list_ids`, sorted. `not_fetched` counts `ArtRelation`s whose target is not in `doc_ids`; the generator reports them apart.

Label rule: `Titel` with surrounding white space removed. `nr` uses the same rule. A heading keeps its full `Titel`.

- [ ] **Step 0: Invariant.** Each relation record of the source is in the snapshot exactly one time, and `live` is true exactly if a version is in force on the snapshot date.
- [ ] **Step 1: Fixtures.** Save true replies, with article text removed, for documents 1000001 and 1018092 (reduced to 2 headings and 4 articles), the relation calls, and one empty-structure document (Review Focus 1).
- [ ] **Step 2: Failing tests:** `test_in_force_boundaries` (start equal to the snapshot date is in force; end equal to the snapshot date is not; both empty is in force), `test_parse_document_tree_parents`, `test_empty_structure_gives_no_nodes`, `test_article_cur_is_version_in_force`, `test_article_without_live_version`, `test_doc_rels_fields`, `test_duplicate_relation_id_stored_once`, `test_load_requests_deep_only_for_versions_in_force` (fake fetcher records URLs), `test_paging_reads_all_pages`.
- [ ] **Step 3:** Run; they fail. Implement. Run; they pass.
- [ ] **Step 4: Mutation.** Change `<=` to `<` in `in_force`; `test_in_force_boundaries` must fail. Restore.
- [ ] **Step 5:** Commit.

### Task 4: Generator

**Files:**
- Create: `tools/generate.py`, `tests/test_generate.py`

**Interfaces:**
- Consumes: `Snapshot` and the Lean names of Task 1.
- Produces:

```python
def heap_code(i: int, n: int) -> int            # code of in-order element i (0-based) in the balanced tree of n elements; matches T.at
def lean_tree(items: list[str]) -> str          # Lean term of type T α from rendered elements
def lean_str(s: str) -> str                     # Lean string literal; escapes ", \, line breaks, and control characters
def classify(snap: Snapshot) -> dict[str, list[int]]   # the expected rid list of each check, computed in Python
def write_lean(snap: Snapshot, out: Path, block: int = 400, docs_per_module: int = 50) -> dict   # returns counts
def main(argv) -> int                           # --slice FILE --cache DIR --out DIR --results DIR
```

Output: `BeLaw/Index.lean` (`def index : T Nat`), `BeLaw/D/D00000.lean …` (`def d<sid> : Doc`), `BeLaw/C/C00000.lean …` (relation lists of at most `block` entries and one theorem for each check function and block), `BeLaw.lean` (imports), `results/counts.json`, `results/faults.csv.gz` (columns `class,rid,host,host_ver,rtype,target,art,ver,nr`), `results/theorems.csv.gz` (columns `module,theorem,check,relations,faults`). Theorem name: `C<module>_<check>_<block>`.

A relation whose target is absent gets position `0`. An `ArtRelation` whose target document is not in `doc_ids` is not emitted; it is counted in `counts.json` as `art_rels_target_not_fetched`. An `ArtRel` into a document that is in the index but has no data module uses a `Doc` with empty nodes and the true `hasContent`.

`counts.json` keys: `source`, `snapshot_date`, `documents_indexed`, `documents_with_data`, `nodes`, `articles`, `articles_live`, `doc_rels`, `art_rels`, `art_rels_target_not_fetched`, `theorems`, one key for each check (`doc_faults`, `art_doc_faults`, `art_no_content`, `art_faults`, `art_nr_faults`, `art_not_live`, `art_old_ver`), and `relation_types` (id → name → count).

- [ ] **Step 0: Invariant.** The number of relations in the Lean modules is equal to the number in the snapshot minus `art_rels_target_not_fetched`, and each expected list in a theorem is the list that `classify` computed.
- [ ] **Step 1: Failing tests:** `test_heap_code_matches_reference_lookup` (a Python copy of `T.at` finds element `i` at `heap_code(i, n)` for all `n` from 1 to 40), `test_lean_str_escapes` (Review Focus 3: `"`, `\`, `\n`, a tab), `test_classify_seeded_faults` (a hand-made snapshot with one case of each class), `test_missing_target_gets_position_zero_and_is_listed` (Review Focus 4), `test_empty_document_renders_leaf` (Review Focus 1), `test_counts_agree_with_snapshot`, `test_generated_package_builds` (generate from the hand-made snapshot into a temporary copy of the package; `lake build` exits 0), `test_generated_mutation_fails` (remove one rid from one generated theorem; `lake build` exits non-zero).
- [ ] **Step 2:** Run; they fail. Implement. Run; they pass.
- [ ] **Step 3: Mutation.** Make `classify` skip `art_nr_faults`; `test_generated_package_builds` must fail, because the kernel list differs. Restore.
- [ ] **Step 4:** Commit.

### Task 5: Guards, README, and the pipeline script

**Files:**
- Create: `tools/check_lean_source.py`, `tools/check_counts.py`, `tools/render_readme.py`, `tools/README.template.md`, `tools/run-all.sh`, `tests/test_guards.py`, `LICENSE`

**Interfaces (Produces):**

```python
# check_lean_source.py: main(argv) -> int; exit 1 if a .lean file under BeLaw/ holds native_decide, sorry, axiom, "import Mathlib", or a generated file imports more than BeLaw.Basic and BeLaw.Index and BeLaw.D.*
# check_counts.py: main(argv) -> int; counts relations and theorems in the generated Lean text and compares them with results/counts.json and results/theorems.csv.gz
# render_readme.py: render(template: str, counts: dict) -> str; "{{key}}" and "{{key|,}}" (thousands separator); an unknown key raises KeyError
```

`run-all.sh`: `fetch+generate → check_lean_source → lake build → check_counts → render_readme`. It stops at the first failure.

The README template states in its first paragraph: the scope is the Vlaamse Codex, and this is not an official version of the law, with a link to `https://codex.vlaanderen.be`. It has the sections: In one minute, What the check proves, What it does not prove, Results, Kept apart, How it works, Limits, Sources and licence, Reproduce, Related work. The licence section states that the data licence is not verified.

- [ ] **Step 0: Invariant.** A README number can differ from `counts.json` only if `render_readme` fails, and a forbidden Lean construct fails the pipeline.
- [ ] **Step 1: Failing tests:** `test_source_check_rejects_each_forbidden_word` (4 cases), `test_source_check_accepts_basic`, `test_counts_check_detects_dropped_relation` (remove one entry from a generated list), `test_render_unknown_key_raises`, `test_render_thousands`, `test_template_has_no_digit_run_outside_placeholders` (no number of 3 or more digits in the template text outside `{{…}}`, URLs, and dates).
- [ ] **Step 2:** Run; they fail. Implement. Run; they pass.
- [ ] **Step 3: Mutation.** Remove `sorry` from the forbidden list; its test must fail. Restore.
- [ ] **Step 4:** Commit.

### Task 6: The slice

**Files:**
- Create: `slice/codex-slice.json`, `tools/make_slice.py`, generated `BeLaw/**`, `results/**`, `README.md`
- Modify: the spec (findings), `tools/README.template.md` (limits)

**Interfaces:** `slice/codex-slice.json` = `{"seed": 1018092, "docs": [ids], "deep": [ids]}`. `make_slice.py` does a breadth-first walk over `DocumentRelaties` targets with `HeeftInhoud = true` from the seed, in ascending id order at each level, until 200 documents. `deep` is the longest prefix of `docs` whose versions in force need at most 2,400 requests (40 minutes at the default rate).

- [ ] **Step 0: Invariant.** The committed results are the output of `tools/run-all.sh` on the committed slice file and the snapshot date in `counts.json`.
- [ ] **Step 1:** Run `make_slice.py`. Commit the slice file.
- [ ] **Step 2:** Run the download in the background. Record requests, wall time, and the mean reply time.
- [ ] **Step 3:** Run `tools/run-all.sh`. All steps must pass. Record the `lake build` time and the kernel time for each relation.
- [ ] **Step 4: Mirror question.** Count, over the slice, the `DocRel` pairs `Wijzigt`/`Gewijzigd bij` that share one source `Id`. If all pairs share the `Id`, the mirror check proves nothing: do not build it, and state that in the README limits. If the pairs have different `Id`s, write the finding in the spec; the check is then a follow-up, not part of this plan.
- [ ] **Step 5:** Read 5 reported faults by hand against the API and `codex.vlaanderen.be`. Write the outcome in the README template (text, not numbers). A fault that is an adapter bug gets a failing test first, then the fix.
- [ ] **Step 6:** Write the measured findings in the spec: relation types, inverse pairs, request counts, the estimate for the full run, and the command for it.
- [ ] **Step 7:** Run the full test suite and `tools/run-all.sh` one more time from a clean generated tree. Commit.
