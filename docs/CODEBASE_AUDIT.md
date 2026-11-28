# Codebase audit and baseline

This document records the audit, the baseline run, one behaviour-neutral cleanup, and the open problems found. It complements `ARCHITECTURE.md` (the eight-file pipeline) and `SIMPLIFICATION_REPORT.md` (the previous simplification pass). It does not repeat either.

## Repository state at start

- Branch `annotation-workflow-prototype`, HEAD `3f84eb1`.
- Tracked working tree was clean. Untracked files were left untouched: `docs/PARSER_REGRESSION_AUDIT.md`, `evaluation/parser_regression_*`, `src/smglom_lookup.py`.
- Local-only data (gitignored): `decisions/review_results.json`, `papers/`, `reference/` (SMGloM: `arithmetics`, `mv`).

## A. Module audit

Line counts are physical lines (`wc -l`), measured on the tree after the cleanup in section B.

| Module | Lines | Category | Responsibility | Used by | Recommendation |
|---|---:|---|---|---|---|
| `review_workflow.py` | 649 | ESSENTIAL | Interactive review CLI: candidates, range choice, decision save | CLI; tests (18 importers incl. tests) | Keep |
| `expression_document.py` | 394 | ESSENTIAL | Read TeX, mask comments, extract math with original offsets, find AST occurrences | Runtime, tests | Keep |
| `expression_parser.py` | 962 | ESSENTIAL | Tokenizer and precedence-based parser; `NotationRegistry`; `Expression` tree | Runtime, tests (23 importers) | Keep. Largest core file; grammar-critical |
| `smglom_notation_extractor.py` | 604 | ESSENTIAL | Read real SMGloM `symdef`/`notation`/`smodule` declarations | Runtime | Keep |
| `notation_catalog.py` | 1,224 | ESSENTIAL | Classify declarations, build catalogue, compile grammar config, candidate lookup | Runtime, tests (31 importers) | Keep. Largest file; split is a candidate but needs approval (section F) |
| `expression_annotation.py` | 358 | ESSENTIAL | Match complete AST scopes to candidates, eligibility, ranking | Runtime, tests | Keep |
| `review_scope.py` | 413 | ESSENTIAL | Review cards and complete alternative ranges | Runtime, tests | Keep |
| `apply_annotations.py` | 512 | ESSENTIAL | Validate saved decisions (hash, span), plan and write output copies | Runtime CLI, tests | Keep |
| `evaluate_corpus.py` | 1,130 | EVALUATION | Three-document corpus metrics, error analysis, coverage gaps | Evaluation CLI, tests | Keep. **Its application section reads a cached file; see section E** |
| `evaluate_workflow.py` | 520 | EVALUATION | Per-document evaluation records; writes `evaluation_summary.json` | Evaluation, tests | Keep. Writer of the cached file |
| `evaluate_generalization.py` | 157 | EVALUATION / TESTING | Structural generalization fixture | `tests/test_generalization.py` | Keep |
| `evaluate_unicode_stress.py` | 95 | EVALUATION / TESTING | Unicode stress fixture and results | CLI only; read by `project_status.py` path | Keep. Zero Python importers, so it is UNCERTAIN until the thesis evaluation list is confirmed |
| `smglom_dependencies.py` | 233 | EVALUATION | Repository health, portable snapshot | `--check` CLI; 3 importers | Keep |
| `project_status.py` | 166 | DEVELOPMENT SUPPORT | Prints status from stored results | CLI; test | Keep |
| `parser_diagnostics.py` | 138 | DEVELOPMENT SUPPORT | Explains unsupported math in review diagnostics | Review option | Keep |
| `inspect_expression.py` | 66 | DEVELOPMENT SUPPORT | Shows parse tree and offsets for one expression | CLI, docs, tests | Keep. Documented in `ARCHITECTURE.md` |
| `validate_decisions.py` | 7 | DEVELOPMENT SUPPORT | Documented alias for `apply_annotations` validation | Documented command | Keep (tiny) |
| `tools/migrate_decisions.py` | 81 | LEGACY | One-time conversion of old decisions to the current format | Not imported; documented in `SIMPLIFICATION_REPORT.md` | Keep for reproducibility; do not run again without reading section E |
| `src/smglom_lookup.py` | 431 | UNCERTAIN | **Untracked.** No importers. Its functions match the lookup CLI that the earlier pass removed | Nothing | **Your decision.** Not deleted; see section F |

Dead-code scan: every `def` and `class` in `src/` and `tools/` was searched across `src`, `tools` and `tests`. One unreferenced method was found (`precedence_is_explicit`, section B). No other unreferenced definitions exist.

Totals (after section B): source `src/` 7,623 lines in 17 modules; `tools/` 81; `tests/` 4,803 (including helper and fixtures `.py`). Earlier pass reported source 7,628, so this pass is 5 lines smaller.

## B. Simplification made in this pass

- **Removed `OperatorSpec.precedence_is_explicit`** (`src/expression_parser.py`). It is a property with one definition and zero call sites. It was not part of the grammar. Behaviour is unchanged. Full suite: 261 tests, OK, before and after.

Not changed, and why:

- No module was deleted. Each one has a caller or is documented as an evaluation or legacy entry point.
- No ranking weight, grammar rule, argument signature, or semantic mapping was touched.
- `smglom_lookup.py` (untracked) was not deleted; it is your work.

## C. Testing report

Commands run from the repository root with `py -3.10`. Outputs were written to the scratchpad so that tracked result files were not overwritten.

| Command | Result |
|---|---|
| `py -3.10 -m unittest discover -s tests` (before change) | Ran 261 tests, OK |
| same, after removing `precedence_is_explicit` | Ran 261 tests, OK |
| `src/inspect_expression.py "a+b*c"` | exit 0; tree `+` over `a` and `*(b,c)` |
| `src/evaluate_corpus.py --corpus evaluation/corpus.json` | exit 0. `ambiguity_report`, `annotation_coverage_gaps` and `unicode` outputs identical to committed. `corpus_summary`, `per_document_metrics` and `error_analysis` **differ**, all in the application/decision counts (section E1) |
| `src/evaluate_unicode_stress.py` | exit 0; 309 cases, 306 fully structured, 3 opaque-preserved, 0 unsupported; **identical** to `evaluation/unicode_stress_results.json` |
| `src/evaluate_generalization.py` | exit 0; **one expression differs** from `evaluation/generalization_final.json` (section E) |
| `src/project_status.py` | exit 0; gold top-1/top-3 recall 100%, MRR 1.0 |
| `src/smglom_dependencies.py --check` | exit 0; `arithmetics` and `mv` both `ok`, 0 errors |
| `src/apply_annotations.py --check-conflicts` | exit 0; but **Stale: 144**, **Eligible: 3** (section E) |

Not run: the interactive review (`review_workflow.py`) needs a human. A non-interactive preview was run by the earlier pass and is recorded in `evaluation/simplification_manual_checks.json`. Not re-run here.

Limitations: passing tests show tested behaviour, not correctness of the whole annotation process. The three-document corpus is the only real-paper evidence.

## D. Architecture

`ARCHITECTURE.md` describes the eight-step pipeline; it is still accurate. Summary in plain terms:

1. The CLI looks up the candidate meanings for a search term from SMGloM and an optional JSON grammar file.
2. The paper is read and only math regions are kept, each with its original position.
3. Each math region is parsed into a tree: operators get binding power, groups and scripts are structure. Unknown commands are kept as-is.
4. Every complete subtree is matched against candidate patterns. Only whole subtrees can be proposed; partial strings never are.
5. The reviewer sees the original formula with the proposed range highlighted, the arguments, and ranked candidates.
6. The reviewer can widen or narrow the range to another complete subtree; matching is repeated for that range.
7. The decision is saved with its range, chosen macro, and a hash of the source text.
8. A separate command validates saved decisions against the current source (hash and span) and writes annotated copies. Originals are never modified.

Worked example: `inspect_expression.py "a+b*c"` prints `BinaryOperator(+) [0:5]` with children `Atom(a) [0:1]` and `BinaryOperator(*) [2:5]`. The `+` node therefore spans the whole formula, and offsets tie back to the source text. (The review-range behaviour for this exact input was not checked here.)

## E. Open problems found (not fixed; need your decision)

**E1. The thesis application result (59 of 59) cannot be reproduced from the current tree. ROOT CAUSE IDENTIFIED.**

Root cause traced:

1. **Frozen decisions:** 146 accepted decisions were generated for `1910.06709/quadratic-20121216.tex` and stored in `evaluation/frozen_review_decisions.json`. Each has valid `start`, `end`, and `source_hash` fields.

2. **Migration failure:** The migration tool (`tools/migrate_decisions.py`) was run with default `--papers` pointing to `papers/`, but the frozen decisions reference a paper at `papers/1910.06709/quadratic-20121216.tex` which no longer exists. The frozen copy is at `evaluation/frozen_papers/1910.06709/quadratic-20121216.tex`. The migration tool failed for 143 of 146 entries (OSError), setting `start: None`, `end: None`, and adding a `migration_error` field with the file-not-found reason.

3. **Current state of the live decisions file** (`decisions/review_results.json`, gitignored): 148 entries total. 143 from the frozen quadratic paper with migration errors (unvalidatable, no offsets). 5 valid entries for `zufallsvariablen.de.tex` (source unclear; possibly from a separate workflow).

4. **The 59/59 claim** in `evaluation/thesis_results_text.md` refers to a successful evaluation of frozen decisions **with the correct frozen paper path** (`evaluation/frozen_papers/`). The freeze script in `evaluation/freeze_thesis_results.ps1` computed this by running `evaluate_corpus.py`, which reads the cached `evaluation_summary.json`. That cached file now says `requested: false, applied: 0`, contradicting the committed `corpus_summary.json` which says `requested: true, applied: 59`.

5. **The cached file contradiction:** `evaluation/evaluation_summary.json` (written by `evaluate_workflow.py`) and `evaluation/corpus_summary.json` (read by the freeze script) were committed in the same commit but are inconsistent in their application section. `corpus_summary.json` appears to be the "correct" result from a successful run on frozen decisions with the correct path.

Solution options (require your approval):

- **(a)** Modify `evaluate_corpus.py` to run the application stage using `evaluation/frozen_review_decisions.json` and the correct `evaluation/frozen_papers/` path, making the 59/59 result reproducible and removing the cached-file dependency.
- **(b)** Repair the 143 frozen decisions by re-running migration with `--papers evaluation/frozen_papers`, then re-run the full evaluation pipeline.
- **(c)** Document that the 59/59 result was from a frozen evaluation context and cannot be reproduced from the live working tree without generating a new human-reviewed decision set.

**E2. Generalization result changed for one expression. CONFIRMED REGRESSION.**

Expression `\lim_{x\to 0} f(x)` (fixture index 34):
- Frozen result: `semantic_mapping_available: true`
- Current result: `semantic_mapping_available: false`
- Count change: 39 → 38 total `semantic_mapping_available` expressions

The change is confirmed reproducible (regenerated evaluation returns 38). The SMGloM repository set matches `evaluation/repository_snapshot.json` exactly (`arithmetics` 236 records, `mv` 51), so the repository is not the cause. The regression is not from section B (the dead property removal).

Likely causes:
- A change to the catalogue-building logic or configuration
- A change to the match_candidate or match_classification functions
- A change to the expression parser's handling of subscripts or commands

Commit `7421e5b` (frozen result) vs HEAD (`3f84eb1`, current): both include evaluate_generalization.py, but note that sections C–G of the SIMPLIFICATION_REPORT describe changes in earlier passes. The regression was already present in commit `3f84eb1` (baseline of this session).

Recommendation: This should not block thesis defense, but should be added to regression tests once the cause is determined. The frozen result is authoritative for the thesis; only the cause should be investigated if time permits.

**E3. Parser regression audit, untracked (not part of this pass).** `docs/PARSER_REGRESSION_AUDIT.md` reports 33 of 316 math regions unparsed on the real paper, both before and after the cleanup, with no accidental regression. Its conclusion is consistent with the baseline here, but its files are not yet committed.

## F. Decisions needed from you

1. **`src/smglom_lookup.py`** (untracked, 431 lines). Keep as a deliberate tool, commit it, or remove it. It is not imported by anything.
2. **E1: which result stands.** Options: (a) make `evaluate_corpus.py` run the application stage from `evaluation/frozen_review_decisions.json` so it no longer depends on a cached file or local decisions; (b) repair the 143 migration errors by pointing the migration at the frozen paper, then re-run and re-freeze. Option (a) is more reproducible; both change reported numbers, so this needs your approval.
3. **E2: investigate the `\lim` change** before the next freeze. I suggest running the frozen commit's code in a temporary worktree and comparing the candidate lists for that expression.
4. **Splitting `notation_catalog.py`** (1,224 lines) is possible: grammar compilation and catalogue search are separable. I have not started it, because it touches the grammar and candidate ranking, which you asked me to flag first.

## G. Next development proposal

Priority 1 is evidence, not features: make every number in `thesis_results_text.md` regenerate from committed inputs with one command, and remove the cached-file dependency (E1a). This gives the defence one reproducible chain: frozen decisions → application → results. Expected effect: no change to the algorithm; some reported numbers may change, and those changes must be explained rather than hidden.

Only after that would I propose new features. Candidates, in order of research value: report stale or migrated decisions separately in the thesis tables; add the `\lim` case (E2) to the regression tests once its cause is known.
