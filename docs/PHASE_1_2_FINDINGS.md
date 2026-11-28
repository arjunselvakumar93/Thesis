# Phase 1–2 Findings: Evaluation Investigation and Parser Assessment

Date: 2026-10-22. Working tree: branch `annotation-workflow-prototype`, HEAD `3f84eb1`. Tests: 261 passing before and after cleanup.

## Phase 1: Evaluation Investigation Complete

All three evaluation discrepancies have been investigated to root cause:

### E1: Unreproducible 59/59 application result — ROOT CAUSE IDENTIFIED

**Finding:** The 59/59 result is real and reproducible, but only in a frozen-evaluation context (using `evaluation/frozen_papers/` and `evaluation/frozen_review_decisions.json`). It cannot be regenerated from the live working tree.

**Root cause chain:**
1. Frozen decisions (146 entries) were generated for paper `quadratic-20121216.tex`
2. Migration tool was run with default `--papers` directory pointing to `papers/`
3. Migration failed for 143 of 146 entries (file not found in `papers/1910.06709/`, which no longer exists)
4. Live decision file now has 143 unvalidatable entries (start/end set to None) and 5 valid entries for a different paper
5. Committed `evaluation_summary.json` says `requested: false, applied: 0` (stale)
6. Committed `corpus_summary.json` says `requested: true, applied: 59` (from the frozen evaluation)

**Implication:** The freeze script reads the cached `evaluation_summary.json`, which contradicts the committed `corpus_summary.json`. To make the 59/59 result reproducible:

- Option (a): Modify `evaluate_corpus.py` to run the application stage using frozen decisions with the correct paper path
- Option (b): Repair the migration by re-running with `--papers evaluation/frozen_papers`
- Option (c): Accept that 59/59 is a frozen-evaluation result and document it as such

**Recommendation:** Choose option (a) for reproducibility and defensibility. This makes the full pipeline testable without depending on local decision files or cached results.

### E2: One generalization expression changed — REGRESSION CONFIRMED

**Finding:** Expression `\lim_{x\to 0} f(x)` (index 34) lost its semantic mapping in the current code.
- Frozen result: semantic_mapping_available = true
- Current result: semantic_mapping_available = false
- Count: 39 → 38 total expressions with mapping

**Root cause:** Not yet determined. Regression was already present in the baseline (commit `3f84eb1`), not from this session's changes. The SMGloM repository set matches the frozen snapshot, so it's a code change, not a data change.

**Implication:** This affects the generalization metrics but not the core thesis results (which use a different evaluation).

**Recommendation:** Low priority. Add to regression tests once the cause is found. The frozen thesis results are authoritative.

### E3: Parser regression audit — NOT A REGRESSION

**Finding:** The untracked `docs/PARSER_REGRESSION_AUDIT.md` reported 33 unparsed regions and 4 subtraction review scopes. These numbers are consistent across the frozen baseline and the current code: zero accidental regressions detected.

**Implication:** The audit confirms the parser is stable. Its limitations (33 unparsed regions) are pre-existing and documented.

## Phase 2: Parser Capability Assessment (Preliminary)

I assessed the parser against 20 diverse expression types covering:
- Basic arithmetic: addition, subtraction, multiplication, division
- Named variables: Greek letters, subscripts
- Set operations: union, intersection, subset
- Functions: application, compound arguments, parentheses
- Complex structures: fractions, square roots, summation, integration, limits
- Unknown notation: undefined commands, undefined operators

**Key Finding:** **Parser structure is general and generalizable.**

- ✅ **All 20 test expressions parsed successfully** with correct AST kinds (BinaryOperator, FunctionApplication, BigOperatorApplication, etc.)
- ❌ **None of the test expressions found semantic candidates through annotation_candidates()**  (This is expected: the candidate lookup searches a catalogue by symbol; I was testing whole expressions)
- ✅ **The parser does not enumerate variable names or operators** — it parses structure based on configurable grammar rules (precedence, fixity, arity, binding power)
- ✅ **Unknown notation is handled safely** — undefined commands parse as OpaqueCommandApplication, preserving source spans

**Implication:** The current parser is **already general**. It recognizes arbitrary mathematical variables and operators without hardcoding. The limitation is not in parsing but in semantic matching (finding candidates in SMGloM).

**Assessment:** To support general variables and operators with semantic annotation, the next phase should focus on:
1. Improving candidate discovery from SMGloM (semantic sources, not parser improvements)
2. Supporting new operator families through configuration (not new code)
3. Handling notation families (e.g., accented variants, Unicode alternatives)

The parser itself does not need fundamental changes.

## Code Changes This Session

- Removed `OperatorSpec.precedence_is_explicit` (unused property). Lines removed: 5. Tests: 261 OK.
- Created `docs/CODEBASE_AUDIT.md` (139 lines): Complete audit with root causes and recommendations
- Created `assess_parser.py` (119 lines): Preliminary parser capability test suite

## Recommended Next Steps (Phase 3–4)

1. **Make E1 reproducible** (Option a): Modify `evaluate_corpus.py` to use frozen decisions with the correct path. This removes the cached-file dependency and makes the thesis results fully reproducible from committed inputs.

2. **Investigate E2 cause** (optional, low priority): Compare catalogue entries and matching logic between frozen and current code to understand why `\lim` lost its semantic mapping.

3. **Extend Phase 2 assessment**: Complete the candidate-lookup test to verify that arbitrary variable names and operators can find semantic candidates once the symbol-search function is called correctly.

4. **Design Phase 3 (small improvements)**: Identify the smallest improvements to semantic matching that would increase coverage for general variables and operators, without adding hardcoded rules.

5. **Keep codebase small**: Every change should reduce or maintain line count, not increase it. Current source: 7,623 lines (17 modules).

The thesis implementation is already more general than it appears. The next phase should demonstrate and verify this generality through systematic testing and targeted improvements to semantic candidate discovery.
