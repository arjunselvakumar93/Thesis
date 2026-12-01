"""Independent flat regex baseline, using actual local SMGloM declarations."""

import hashlib
import io
import json
import re
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from expression_document import (find_regex_occurrences, find_regex_review_matches, regex_diagnostic_report,
                                 find_hybrid_occurrences, HYBRID_PROFILE)
from notation_catalog import compile_regex_catalog, build_catalog
from smglom_notation_extractor import scan_available_smglom
import review_workflow
import apply_annotations
from review_scope import build_review_scopes, render_review_scope


from ast_test_helpers import development_catalogue


@development_catalogue
class TestRegexAnnotation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = scan_available_smglom(quiet=True)
        cls.entries = build_catalog(cls.records)
        cls.patterns = compile_regex_catalog(cls.entries)

    def select(self, macro, notation=None):
        return [pattern for pattern in self.patterns if pattern["entry"]["macro"] == macro
                and (notation is None or pattern["template"] == notation)]

    def accepted_decision(self, paper, macro, notation, method="regex"):
        selected = {p["pattern_id"] for p in self.select(macro, notation)}
        match = find_regex_review_matches(paper, self.patterns, selected, method=method)[0]
        candidate = next(c for c in match["regex_candidates"] if c["macro"] == macro)
        return review_workflow.build_review_decision(match, candidate, match["classification"], paper)

    def test_complete_catalogue_is_classified_without_ast_readiness_flags(self):
        self.assertEqual(len(self.patterns), len(self.entries))
        self.assertTrue(all(p["status"] in {"annotation-capable", "recognition-only", "unsupported"}
                            and p["reasons"] for p in self.patterns))
        entry = deepcopy(self.select("adivide", r"\frac{#1}{#2}")[0]["entry"])
        entry["classification"] = {"grammar_supported": False, "annotation_ready": False}
        self.assertEqual(compile_regex_catalog([entry])[0]["status"], "annotation-capable")

    def test_flat_fraction_source_and_absolute_argument_offsets(self):
        source = "prose\n$ \\frac{a+b}{c-d} $ suffix"
        matches = find_regex_occurrences(source, self.select("adivide", r"\frac{#1}{#2}"))
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match["arguments"], ["a+b", "c-d"])
        self.assertEqual(match["matched_source"], r"\frac{a+b}{c-d}")
        self.assertTrue(match["annotation_ready"])
        self.assertEqual(source[match["start"]:match["end"]], match["matched_source"])
        for argument, (start, end) in zip(match["arguments"], match["argument_spans"]):
            self.assertEqual(source[start:end], argument)
        self.assertEqual(match["line"], 2)
        self.assertTrue(match["patterns"][0]["provenance"]["file"])

    def test_single_token_arguments_and_longer_token_boundaries(self):
        patterns = self.select("adivide", r"\frac{#1}{#2}")
        for expression, arguments in ((r"\frac a b", ["a", "b"]),
                                      (r"\frac\alpha b", [r"\alpha", "b"]),
                                      (r"\frac12", ["1", "2"])):
            with self.subTest(expression=expression):
                matches = find_regex_occurrences("$" + expression + "$", patterns)
                self.assertEqual(matches[0]["arguments"], arguments)
        self.assertEqual(find_regex_occurrences(r"$\frac a bc$", patterns), [])

    def test_command_prefix_collisions_and_escaped_backslashes(self):
        patterns = self.select("adivide", r"\frac{#1}{#2}")
        for expression in (r"\fraction{a}{b}", r"\myfrac{a}{b}", r"\\frac{a}{b}"):
            with self.subTest(expression=expression):
                self.assertEqual(find_regex_occurrences("$" + expression + "$", patterns), [])

    def test_whitespace_spacing_commands_and_offset_preserving_comments(self):
        patterns = self.select("adivide", r"\frac{#1}{#2}")
        source = "$\\frac \\, { a+b }% hidden \\frac{x}{y}\n \\; {c}$"
        matches = find_regex_occurrences(source, patterns)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["arguments"], [" a+b ", "c"])
        self.assertIn("% hidden", matches[0]["matched_source"])
        self.assertEqual(find_regex_occurrences("% $\\frac{a}{b}$\n", patterns), [])

    def test_indexed_and_unindexed_roots_use_separate_real_notations(self):
        matches = find_regex_occurrences(r"$\sqrt[3]{x}$", self.select("aroot"))
        self.assertEqual(matches[0]["arguments"], ["3", "x"])
        self.assertEqual(find_regex_occurrences(r"$\sqrt{x}$", self.select("aroot")), [])
        self.assertEqual(find_regex_occurrences(r"$\sqrt{x}$", self.select("asqrt"))[0]["arguments"], ["x"])

    def test_reordered_slots_follow_real_signature_order(self):
        patterns = [p for p in self.select("imply") if p["template"].startswith("#2")]
        self.assertTrue(patterns)
        matches = find_regex_occurrences(r"$y\mathrm{if}x$", patterns)
        self.assertEqual(matches[0]["arguments"], ["x", "y"])
        self.assertGreater(matches[0]["argument_spans"][0][0], matches[0]["argument_spans"][1][0])

    def test_repeated_slots_enforce_surface_equality(self):
        patterns = self.select("infsequi")
        self.assertTrue(patterns)
        matches = find_regex_occurrences(r"$a^2,a^3,\ldots$", patterns)
        self.assertEqual(matches[0]["arguments"], ["a", "2", "3"])
        self.assertEqual(find_regex_occurrences(r"$a^2,b^3,\ldots$", patterns), [])
        self.assertGreater(patterns[0]["specificity"]["repeated_constraints"], 0)

    def test_identical_notation_retains_all_semantic_identities(self):
        patterns = self.select("aplus") + self.select("natplus")
        matches = find_regex_occurrences("$a+b$", patterns)
        self.assertEqual(len(matches), 1)
        self.assertEqual({c["macro"] for c in matches[0]["semantic_candidates"]}, {"aplus", "natplus"})
        self.assertTrue(matches[0]["ambiguous"])

    def test_specificity_is_deterministic_and_independent_of_semantic_names(self):
        self.assertEqual([p["pattern_id"] for p in compile_regex_catalog(self.entries)],
                         [p["pattern_id"] for p in self.patterns])
        self.assertEqual([p["score"] for p in self.patterns],
                         sorted((p["score"] for p in self.patterns), reverse=True))
        fraction = self.select("adivide", r"\frac{#1}{#2}")[0]
        slash = self.select("adivide", r"#1\maincomp{/}#2")[0]
        self.assertGreater(fraction["score"], slash["score"])
        renamed = deepcopy(fraction["entry"])
        renamed.update(macro="test_name_only", module="test_module_only")
        self.assertEqual(compile_regex_catalog([renamed])[0]["score"], fraction["score"])

    def test_overlapping_sequences_and_flat_braced_operands(self):
        patterns = self.select("aplus")
        matches = find_regex_occurrences("${a+b}+c+d$", patterns)
        self.assertTrue(any(m["arguments"] == ["a+b", "c", "d"] for m in matches))
        self.assertTrue(any(m["matched_source"] == "a+b" for m in matches))
        self.assertTrue(any(m["matched_source"] == "c+d" for m in matches))

    def test_missing_semantic_arguments_are_recognition_only(self):
        patterns = self.select("SumOver")
        self.assertEqual(patterns[0]["status"], "recognition-only")
        self.assertIn("missing_semantic_arguments", patterns[0]["reasons"])
        matches = find_regex_occurrences(r"$\sum_{i}{x}$", patterns)
        self.assertEqual(matches[0]["arguments"], ["i", "x"])
        self.assertEqual(matches[0]["argument_slots"], [2, 3])
        self.assertFalse(matches[0]["annotation_ready"])

    def test_nested_and_malformed_arguments_do_not_produce_outer_fraction_matches(self):
        patterns = self.select("adivide", r"\frac{#1}{#2}")
        for expression in (r"\frac{a}{b", r"\frac{}{b}", r"\frac{(a+b)}{c}"):
            with self.subTest(expression=expression):
                self.assertEqual(find_regex_occurrences("$" + expression + "$", patterns), [])
        matches = find_regex_occurrences(r"$\frac{\frac{a}{b}}{c}$", patterns)
        self.assertEqual([m["matched_source"] for m in matches], [r"\frac{a}{b}"])

    def test_literal_delimiters_and_presentation_wrappers(self):
        matches = find_regex_occurrences(r"$\left|x+y\right|$", self.select("absolutevalue"))
        self.assertEqual(matches[0]["arguments"], ["x+y"])
        self.assertEqual(matches[0]["matched_source"], r"\left|x+y\right|")

    def test_long_near_misses_are_bounded(self):
        patterns = self.select("adivide", r"\frac{#1}{#2}")
        started = time.perf_counter()
        self.assertEqual(find_regex_occurrences("$\\frac{" + "x" * 20000 + "}{b$", patterns), [])
        self.assertLess(time.perf_counter() - started, 5)

    def test_crlf_unicode_and_partial_command_operands_keep_exact_offsets(self):
        patterns = self.select("adivide", r"\frac{#1}{#2}")
        source = "Unicode \u03b1\r\n$\\frac{a}\r\n{b}$"
        match = find_regex_occurrences(source, patterns)[0]
        self.assertEqual(source[match["start"]:match["end"]], "\\frac{a}\r\n{b}")
        self.assertEqual(match["argument_spans"], [(source.index("{a}") + 1, source.index("{a}") + 2),
                                                (source.index("{b}") + 1, source.index("{b}") + 2)])
        equality = self.select("eq")
        self.assertEqual(find_regex_occurrences(r"$x=\mathfrak{P}$", equality), [])

    def test_parser_and_procedural_balance_helpers_are_never_called(self):
        failure = AssertionError("AST or procedural argument parsing invoked")
        with patch("expression_parser.ExpressionParser.parse", side_effect=failure), \
             patch("expression_parser.ExpressionParser", side_effect=failure), \
             patch("expression_document.ExpressionParser", side_effect=failure), \
             patch("expression_document.parse_math_regions", side_effect=failure), \
             patch("expression_document.find_ast_occurrences", side_effect=failure), \
             patch("expression_annotation.match_ast", side_effect=failure), \
             patch("expression_annotation.match_classification", side_effect=failure):
            patterns = compile_regex_catalog([self.select("adivide", r"\frac{#1}{#2}")[0]["entry"]])
            with patch("notation_catalog._balanced", side_effect=failure), \
                 patch("notation_catalog.read_group", side_effect=failure), \
                 patch("smglom_notation_extractor.read_group", side_effect=failure), \
                 patch("smglom_notation_extractor.find_matching_delimiter", side_effect=failure):
                matches = find_regex_occurrences(r"$\frac{a}{b}$", patterns)
        self.assertEqual(matches[0]["arguments"], ["a", "b"])

    def test_diagnostic_is_read_only_and_reports_coverage_not_accuracy(self):
        paper = ROOT / "tests/fixtures/general_math_expressions.tex"
        before = hashlib.sha256(paper.read_bytes()).hexdigest()
        report = regex_diagnostic_report(self.entries, paper)
        self.assertEqual(report["catalogue"]["total"], len(self.entries))
        self.assertEqual(report["matching"]["occurrences"],
                         report["matching"]["annotation_capable_occurrences"]
                         + report["matching"]["recognition_only_occurrences"])
        self.assertIn("not semantic accuracy", report["measurement"])
        self.assertEqual(hashlib.sha256(paper.read_bytes()).hexdigest(), before)

    def test_comment_only_arguments_are_not_nonempty_mathematical_arguments(self):
        patterns = self.select("adivide", r"\frac{#1}{#2}")
        source = "$\\frac{% comment is not an operand\n}{b}$"
        self.assertEqual(find_regex_occurrences(source, patterns), [])
        self.assertEqual(find_regex_occurrences(r"$\frac{\%}{b}$", patterns)[0]["arguments"],
                         [r"\%", "b"])

    def test_flat_arguments_do_not_cross_alignment_separators(self):
        patterns = self.select("absolutevalue")
        for expression in (r"\left|a&b\right|", r"\left|a\\b\right|"):
            with self.subTest(expression=expression):
                self.assertEqual(find_regex_occurrences("$" + expression + "$", patterns), [])
        self.assertEqual(find_regex_occurrences(r"$\left|a\&b\right|$", patterns)[0]["arguments"],
                         [r"a\&b"])
        self.assertEqual(find_regex_occurrences("$\\left|a+\nb\\right|$", patterns)[0]["arguments"],
                         ["a+\nb"])

    def test_sizing_and_closing_delimiters_cannot_be_argument_fragments(self):
        self.assertEqual(find_regex_occurrences(r"$\left[x\right]$", self.select("floor")), [])
        self.assertEqual(find_regex_occurrences(r"$\},b$", self.select("seqExtend")), [])

    def test_math_regions_and_lexical_tokens_are_not_partially_joined(self):
        fraction = self.select("adivide", r"\frac{#1}{#2}")
        self.assertEqual(find_regex_occurrences(r"$\frac{a}$ prose ${b}$", fraction), [])
        for source in ("$123$", "$identifier$", r"$\truevalue$"):
            with self.subTest(source=source):
                self.assertEqual(find_regex_occurrences(source, self.select("trueval")), [])

    def test_unanchored_patterns_remain_diagnostic_only_and_cannot_match_empty_text(self):
        compiled = [p for p in self.patterns if p["regex"]]
        generic = [p for p in compiled if p["specificity"]["literal_tokens"] == 0]
        anchored = [p for p in compiled if p["specificity"]["literal_tokens"] > 0]
        self.assertTrue(generic)
        self.assertGreater(min(p["score"] for p in anchored), max(p["score"] for p in generic))
        self.assertTrue(all(p["status"] == "recognition-only" for p in generic))
        self.assertTrue(all(not match["annotation_ready"]
                            for match in find_regex_occurrences("$x+1$", generic)))
        self.assertTrue(all(re.compile(p["regex"]).match("") is None for p in compiled))

    def test_same_scope_bindings_and_provenance_are_preserved_without_duplicates(self):
        patterns = self.select("floor") + self.select("integerinterval")
        matches = find_regex_occurrences("$[0,1]$", patterns)
        self.assertEqual(len(matches), 2)
        self.assertEqual({tuple(match["arguments"]) for match in matches}, {("0,1",), ("0", "1")})
        self.assertTrue(all(match["ambiguous"] and "competing_argument_bindings" in match["reasons"]
                            for match in matches))
        for match in matches:
            self.assertEqual(len(match["patterns"]), len({p["pattern_id"] for p in match["patterns"]}))

    def test_stale_compiler_profiles_are_not_silently_reinterpreted(self):
        pattern = deepcopy(self.patterns[0])
        pattern["profile"] = "flat-v1:argument_units=128,sequence=32,slots=8"
        with self.assertRaisesRegex(ValueError, "profile mismatch"):
            find_regex_occurrences("$x$", [pattern])

    def test_regex_cli_review_persistence_and_application_without_ast(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paper = root / "paper.tex"
            original = b"Before\r\n$\\frac{a+b}{c}$\r\nAfter\r\n"
            paper.write_bytes(original)
            decisions = root / "isolated.json"
            output = root / "annotated"
            captured = io.StringIO()
            failure = AssertionError("AST invoked during regex review/application")
            with patch("expression_parser.ExpressionParser.parse", side_effect=failure), \
                 patch("expression_document.parse_papers", side_effect=failure), \
                 patch("apply_annotations.parse_papers", side_effect=failure), \
                 patch("expression_document.find_ast_occurrences", side_effect=failure), \
                 patch("apply_annotations.find_ast_occurrences", side_effect=failure), \
                 patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                 patch.object(apply_annotations, "scan_available_smglom", return_value=self.records), \
                 patch.object(sys, "argv", ["review_workflow.py", "--method", "regex", "--paper", str(paper),
                                           "--decisions", str(decisions)]), \
                 patch("builtins.input", side_effect=["division", "1", "a"]), redirect_stdout(captured):
                review_workflow.main()
                self.assertEqual(apply_annotations.main(["--decisions", str(decisions), "--papers", str(paper),
                                                         "--output", str(output)]), 0)
            stored = json.loads(decisions.read_text(encoding="utf-8"))
            self.assertEqual(len(stored), 1)
            decision = stored[0]
            self.assertEqual(decision["method"], "regex")
            self.assertIn("compiler_profile", decision)
            self.assertEqual(paper.read_bytes(), original)
            text = original.decode("utf-8")
            expected = text[:decision["start"]] + decision["semantic_suggestion"] + text[decision["end"]:]
            expected = apply_annotations.insert_required_modules(
                expected, {(decision["semantic_repository"], decision["semantic_module"])})
            self.assertEqual((output / paper.name).read_bytes(), expected.encode("utf-8"))
            self.assertIn("regex lexical matching (no AST)", captured.getvalue())
            self.assertIn("catalogue:", captured.getvalue())

    def test_regex_preview_orders_specificity_preserves_ambiguity_and_filters_generic(self):
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory, "paper.tex")
            paper.write_text(r"$a+b+\frac{x}{y}$", encoding="utf-8")
            scopes = build_review_scopes(find_regex_review_matches(paper, self.patterns), (), include_structural=True)
            self.assertEqual([s.match["specificity"] for s in scopes],
                             sorted((s.match["specificity"] for s in scopes), reverse=True))
            self.assertTrue(all(p["specificity"]["literal_tokens"] > 0 for s in scopes for p in s.match["patterns"]))
            fraction = next(s for s in scopes if s.matched_source == r"\frac{x}{y}")
            self.assertGreater(len(fraction.semantic_candidates), 1)
            with patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                 patch.object(review_workflow, "save_decisions") as save, redirect_stdout(io.StringIO()) as output:
                count = review_workflow.run_generic_review("all", self.entries, paper, method="regex", preview=True)
            self.assertGreater(count, 0)
            save.assert_not_called()
            self.assertNotIn("structural_compatibility", output.getvalue())
            self.assertIn("Ambiguous: True", output.getvalue())

    def test_regex_decisions_are_separate_from_legacy_ast_keys_and_default_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paper = root / "paper.tex"
            paper.write_text(r"$\frac{a}{b}$", encoding="utf-8")
            ast_file = root / "review_results.json"
            legacy = {"file": paper.name, "start": 1, "end": 12, "visible_symbol": r"\frac{a}{b}",
                      "decision": "accepted", "semantic_macro": "adivide"}
            ast_file.write_text(json.dumps([legacy]), encoding="utf-8")
            before = ast_file.read_bytes()
            with patch.object(review_workflow, "DECISION_FILE", ast_file), \
                 patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                 patch("builtins.input", side_effect=["1", "a"]), redirect_stdout(io.StringIO()):
                review_workflow.run_generic_review("division", [p["entry"] for p in self.select(
                    "adivide", r"\frac{#1}{#2}")], paper, method="regex")
            self.assertEqual(ast_file.read_bytes(), before)
            regex_file = root / "regex_review_results.json"
            decision = json.loads(regex_file.read_text(encoding="utf-8"))[0]
            self.assertNotEqual(review_workflow.decision_key(legacy), review_workflow.decision_key(decision))
            mixed = root / "mixed.json"
            review_workflow.save_decisions([legacy, decision], mixed)
            self.assertEqual(len(json.loads(mixed.read_text(encoding="utf-8"))), 2)
            legacy_ready = dict(legacy, semantic_suggestion=decision["semantic_suggestion"])
            with self.assertRaisesRegex(ValueError, "separate batches"):
                apply_annotations.materialize_valid_decisions({"valid_matches": [
                    (0, legacy_ready, None), (1, decision, None)]})

    def test_regex_validation_rejects_tampered_profile_identity_captures_and_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory, "paper.tex")
            paper.write_text(r"$\frac{a}{b}$", encoding="utf-8")
            decision = self.accepted_decision(paper, "adivide", r"\frac{#1}{#2}")
            for key, value in (("compiler_profile", "outdated"), ("regex_pattern_id", "missing"),
                               ("method", "ast"),
                               ("semantic_module", "unrelated"), ("arguments", ["b", "a"]),
                               ("argument_spans", [[1, 2], [2, 3]]), ("argument_slots", [2, 1]),
                               ("semantic_suggestion", r"\adivide{b}{a}"), ("decision", "rejected")):
                with self.subTest(field=key):
                    changed = dict(decision, **{key: value})
                    validation = apply_annotations.validate_decisions([changed], self.records, paper)
                    self.assertEqual(validation["valid"], [])
                    self.assertEqual(len(validation["unverifiable"]), 1)
            paper.write_text(r"$\frac{x}{b}$", encoding="utf-8")
            validation = apply_annotations.validate_decisions([decision], self.records, paper)
            self.assertEqual(len(validation["stale"]), 1)

    def test_regex_meanings_and_recognition_only_records_cannot_be_applied(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paper = root / "paper.tex"
            paper.write_text(r"$\sum_{i}{x}$", encoding="utf-8")
            dest = root / "decisions.json"
            for action, answers in (("m", ["m", "a user description"]), ("u", ["u"])):
                with self.subTest(action=action), \
                     patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                     patch("builtins.input", side_effect=answers), redirect_stdout(io.StringIO()):
                    review_workflow.run_generic_review("sum", [p["entry"] for p in self.select("SumOver")],
                        paper, method="regex", decision_file=dest)
                decision = json.loads(dest.read_text(encoding="utf-8"))[-1]
                self.assertEqual(decision["method"], "regex")
                self.assertFalse(decision["annotation_ready"])
                self.assertIsNone(decision["semantic_macro"])
                self.assertIsNone(decision["semantic_suggestion"])
                self.assertEqual(apply_annotations.validate_decisions([decision], self.records, paper)["valid"], [])
            pattern = self.select("SumOver")[0]
            forged = dict(decision, decision="accepted", annotation_ready=True,
                          semantic_macro=pattern["entry"]["macro"],
                          semantic_module=pattern["entry"]["module"],
                          semantic_repository=pattern["entry"]["repository"],
                          semantic_suggestion="\\" + pattern["entry"]["macro"] + "{i}{x}")
            self.assertEqual(len(apply_annotations.validate_decisions([forged], self.records, paper)["unverifiable"]), 1)

    def test_regex_rejection_skip_and_existing_semantic_markup_protection(self):
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory, "paper.tex")
            paper.write_text(r"$a+b$ $\aplus{a,b}+c$", encoding="utf-8")
            scopes = find_regex_review_matches(paper, self.patterns)
            self.assertTrue(scopes)
            self.assertTrue(all(match["original_expression"] == "a+b" for match in scopes))
            for action in ("r", "s"):
                dest = Path(directory, action + ".json")
                with patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                     patch("builtins.input", side_effect=["1", action]), redirect_stdout(io.StringIO()):
                    review_workflow.run_generic_review("addition", [p["entry"] for p in self.select("aplus")],
                                                       paper, method="regex", decision_file=dest)
                decision = json.loads(dest.read_text(encoding="utf-8"))[0]
                self.assertIn(decision["decision"], {"rejected", "skipped"})
                self.assertEqual(apply_annotations.materialize_valid_decisions(
                    apply_annotations.validate_decisions([decision], self.records, paper)), [])
            paper.write_text(r"$a+b\\aplus$", encoding="utf-8")
            self.assertTrue(find_regex_review_matches(paper, self.patterns))

    def test_regex_grouped_sequence_arguments_and_same_span_conflicts_are_safe(self):
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory, "paper.tex")
            paper.write_text("${a,b}+c$", encoding="utf-8")
            first = self.accepted_decision(paper, "aplus", r"\argsep{#1}{\mathbin{\maincomp+}}")
            second = self.accepted_decision(paper, "natplus", r"\argsep{#1}{\mathbin{\maincomp+}}")
            self.assertEqual(first["semantic_suggestion"], r"\aplus{{a,b},c}")
            validation = apply_annotations.validate_decisions([first, second], self.records, paper)
            self.assertEqual(len(validation["valid"]), 2)
            source = paper.read_bytes().decode("utf-8")
            plan = apply_annotations.build_application_plan(source, apply_annotations.materialize_valid_decisions(validation))
            rendered, _, _, count = apply_annotations.render_application_plan(source, plan)
            self.assertEqual(len(plan["same_span_conflicts"]), 1)
            self.assertEqual((rendered, count), (source, 0))

    def test_annotation_output_cannot_overlap_originals(self):
        with tempfile.TemporaryDirectory() as directory:
            papers = Path(directory, "papers")
            papers.mkdir()
            paper = papers / "paper.tex"
            paper.write_text("original", encoding="utf-8")
            for output in (papers, papers / "nested", papers.parent):
                with self.subTest(output=output), self.assertRaises(ValueError):
                    apply_annotations.prepare_output_folder(papers, output)
            self.assertEqual(paper.read_text(encoding="utf-8"), "original")

    def test_default_and_explicit_ast_method_keep_existing_cli_dispatch(self):
        entry = self.select("adivide", r"\frac{#1}{#2}")[0]["entry"]
        for options in ([], ["--method", "ast"]):
            with self.subTest(options=options), \
                 patch.object(sys, "argv", ["review_workflow.py"] + options), \
                 patch("builtins.input", return_value="division"), \
                 patch.object(review_workflow, "find_generic_candidates", return_value=[entry]), \
                 patch.object(review_workflow, "run_generic_review") as run, redirect_stdout(io.StringIO()):
                review_workflow.main()
                run.assert_called_once_with("division", [entry], compact=True)
        with patch.object(sys, "argv", ["review_workflow.py", "--method", "unknown"]), \
             self.assertRaisesRegex(ValueError, "ast, regex or hybrid"):
            review_workflow.main()

    def test_validated_partial_overlap_decisions_produce_no_replacements(self):
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory, "paper.tex")
            source = r"$a+b\cdot c$"
            paper.write_text(source, encoding="utf-8")
            plus = self.accepted_decision(paper, "aplus", r"\argsep{#1}{\mathbin{\maincomp+}}")
            times = self.accepted_decision(paper, "nattimes", r"\argsep{#1}{\mathbin{\maincomp\cdot}}")
            validation = apply_annotations.validate_decisions([plus, times], self.records, paper)
            self.assertEqual(len(validation["valid"]), 2)
            plan = apply_annotations.build_application_plan(source, apply_annotations.materialize_valid_decisions(validation))
            self.assertEqual(len(plan["partial_overlap_conflicts"]), 1)
            rendered, _, _, count = apply_annotations.render_application_plan(source, plan)
            self.assertEqual((rendered, count), (source, 0))

    def test_hybrid_nested_arguments_preserve_outer_and_inner_scopes(self):
        patterns = self.select("adivide", r"\frac{#1}{#2}")
        expression = r"\frac{\frac{a}{b}}{(c-d)}"
        hybrid = find_hybrid_occurrences("$" + expression + "$", patterns)
        regex = find_regex_occurrences("$" + expression + "$", patterns)
        self.assertEqual({m["matched_source"] for m in hybrid}, {expression, r"\frac{a}{b}"})
        self.assertEqual([m["matched_source"] for m in regex], [r"\frac{a}{b}"])
        outer = next(m for m in hybrid if m["matched_source"] == expression)
        self.assertEqual(outer["arguments"], [r"\frac{a}{b}", "(c-d)"])
        self.assertEqual(outer["method"], "hybrid")
        self.assertEqual(outer["matching_profile"], HYBRID_PROFILE)
        self.assertNotIn("nesting_unsupported", outer["reasons"])

    def test_hybrid_nested_index_and_balanced_explicit_sequence_operands(self):
        expression = r"\sqrt[2+{n}]{\frac{x}{y}}"
        matches = find_hybrid_occurrences("$" + expression + "$", self.select("aroot"))
        self.assertEqual(matches[0]["matched_source"], expression)
        self.assertEqual(matches[0]["arguments"], ["2+{n}", r"\frac{x}{y}"])
        self.assertEqual(find_regex_occurrences("$" + expression + "$", self.select("aroot")), [])
        matches = find_hybrid_occurrences("$[a+b]+c$", self.select("aplus"))
        self.assertTrue(any(m["arguments"] == ["[a+b]", "c"] for m in matches))
        self.assertTrue(any(m["matched_source"] == "a+b" for m in matches))

    def test_hybrid_exact_nested_argument_spans_with_comments_crlf_and_unicode(self):
        expression = "\\frac{\u03b1+% hidden closing }\r\n\\frac{b}{c}}{d}"
        source = "Before\r\n$ " + expression + " $\r\nAfter"
        matches = find_hybrid_occurrences(source, self.select("adivide", r"\frac{#1}{#2}"))
        outer = next(m for m in matches if m["matched_source"] == expression)
        self.assertEqual(outer["arguments"], ["\u03b1+% hidden closing }\r\n\\frac{b}{c}", "d"])
        self.assertEqual(source[outer["start"]:outer["end"]], expression)
        for argument, (start, end) in zip(outer["arguments"], outer["argument_spans"]):
            self.assertEqual(source[start:end], argument)

    def test_hybrid_rejects_malformed_or_unsupported_arguments_without_partial_outer_match(self):
        patterns = self.select("adivide", r"\frac{#1}{#2}")
        for expression in (r"\frac{{a}{b}", r"\frac{(a]}{b}", r"\frac{a\}{b}",
                           r"\frac{a&b}{c}", r"\frac{a\\b}{c}",
                           r"\frac{\left(a+b\right)}{c}"):
            with self.subTest(expression=expression):
                self.assertEqual(find_hybrid_occurrences("$" + expression + "$", patterns), [])
        self.assertEqual(find_hybrid_occurrences(r"$\left[x\right]$", self.select("floor")), [])
        self.assertEqual(find_hybrid_occurrences(r"$\left|a\\right|$", self.select("absolutevalue")), [])
        self.assertEqual(find_hybrid_occurrences(r"$x=\mathfrak{P}$", self.select("eq")), [])

    def test_hybrid_reuses_reordered_repeated_and_ambiguous_real_notation(self):
        patterns = [p for p in self.select("imply") if p["template"].startswith("#2")]
        self.assertEqual(find_hybrid_occurrences(r"$y\mathrm{if}x$", patterns)[0]["arguments"], ["x", "y"])
        self.assertEqual(find_hybrid_occurrences(r"$a^2,a^3,\ldots$", self.select("infsequi"))[0]["arguments"],
                         ["a", "2", "3"])
        self.assertEqual(find_hybrid_occurrences(r"$a^2,b^3,\ldots$", self.select("infsequi")), [])
        patterns = [p for p in self.patterns if p["template"] == r"\frac{#1}{#2}"]
        outer = find_hybrid_occurrences(r"$\frac{\sqrt{x}}{y}$", patterns)[0]
        self.assertGreater(len(outer["semantic_candidates"]), 1)
        self.assertTrue(outer["ambiguous"])
        missing = find_hybrid_occurrences(r"$\sum_{i}{\frac{x}{y}}$", self.select("SumOver"))[0]
        self.assertFalse(missing["annotation_ready"])
        self.assertIn("missing_semantic_arguments", missing["reasons"])

    def test_hybrid_uses_group_utilities_without_ast_and_regex_stays_procedurally_independent(self):
        from smglom_notation_extractor import read_group
        failure = AssertionError("Full AST invoked")
        patterns = self.select("adivide", r"\frac{#1}{#2}")
        with patch("expression_parser.ExpressionParser.parse", side_effect=failure), \
             patch("expression_parser.ExpressionParser", side_effect=failure), \
             patch("expression_parser.Expression", side_effect=failure), \
             patch("expression_document.parse_math_regions", side_effect=failure), \
             patch("expression_annotation.match_classification", side_effect=failure):
            with patch("smglom_notation_extractor.read_group", wraps=read_group) as groups:
                matches = find_hybrid_occurrences(r"$\frac{\sqrt{x}}{y}$", patterns)
                self.assertTrue(matches)
                self.assertGreater(groups.call_count, 0)
            with patch("smglom_notation_extractor.read_group", side_effect=AssertionError("procedural group read")), \
                 patch("notation_catalog._balanced", side_effect=AssertionError("procedural balance check")):
                self.assertEqual(find_regex_occurrences(r"$\frac{a}{b}$", patterns)[0]["arguments"], ["a", "b"])

    def test_hybrid_group_size_limit_abstains_without_ast_fallback(self):
        patterns = self.select("adivide", r"\frac{#1}{#2}")
        source = "$\\frac{" + "x" * 5000 + "}{y}$"
        started = time.perf_counter()
        self.assertEqual(find_hybrid_occurrences(source, patterns), [])
        self.assertLess(time.perf_counter() - started, 5)

    def test_hybrid_does_not_cut_a_bare_group_from_an_adjacent_head(self):
        self.assertEqual(find_hybrid_occurrences("$f(x)+y$", self.select("aplus")), [])
        self.assertEqual(find_hybrid_occurrences("$x+f(y)$", self.select("aplus")), [])
        matches = find_hybrid_occurrences("$(a+b)+c$", self.select("aplus"))
        self.assertTrue(any(m["matched_source"] == "(a+b)+c" for m in matches))

    def test_hybrid_does_not_cut_scripted_heads_or_unbraced_script_operands(self):
        for expression in (r"f_{i}(x)+y", r"\mathfrak{F}(x)+y", r"x+f_{i}",
                           r"x+(a)^2", r"a^2+(b)", r"a_i+(b)"):
            with self.subTest(expression=expression):
                self.assertEqual(find_hybrid_occurrences("$" + expression + "$", self.select("aplus")), [])
        matches = find_hybrid_occurrences(r"$a^{x+y}$", self.select("aplus"))
        self.assertEqual([m["matched_source"] for m in matches], ["x+y"])
        matches = find_hybrid_occurrences(r"$\frac{a}{b}^2$", self.select("adivide", r"\frac{#1}{#2}"))
        self.assertEqual([m["matched_source"] for m in matches], [r"\frac{a}{b}"])
        generic = [p for p in self.patterns if p["regex"] and p["specificity"]["literal_tokens"] == 0]
        matches = find_hybrid_occurrences(r"$a_i^2$", generic)
        self.assertEqual({m["matched_source"] for m in matches}, {"a", "i", "2"})
        for expression in (r"f\,(x),y", r"f_{i}\,(x),y"):
            with self.subTest(expression=expression):
                self.assertEqual(find_hybrid_occurrences("$" + expression + "$", self.select("decrealnum")), [])

    def test_hybrid_anchor_filter_preserves_spacing_prefixes_and_region_local_arguments(self):
        source = r"$\,\frac{a}{b}$ $\,\frac{c}{d}$"
        matches = find_hybrid_occurrences(source, self.select("adivide", r"\frac{#1}{#2}"))
        self.assertEqual([m["matched_source"] for m in matches],
                         [r"\,\frac{a}{b}", r"\frac{a}{b}", r"\,\frac{c}{d}", r"\frac{c}{d}"])
        self.assertEqual([m["arguments"] for m in matches], [["a", "b"], ["a", "b"], ["c", "d"], ["c", "d"]])
        for match in matches:
            self.assertEqual(source[match["start"]:match["end"]], match["matched_source"])

    def test_hybrid_cli_nested_review_validation_and_application_without_ast_or_regex_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paper, decisions, output = root / "paper.tex", root / "decisions.json", root / "annotated"
            original = b"Before\r\n$\\frac{\\sqrt{x}}{y}$\r\nAfter\r\n"
            paper.write_bytes(original)
            failure = AssertionError("AST or pure regex fallback invoked")
            with patch("expression_parser.ExpressionParser", side_effect=failure), \
                 patch("expression_parser.ExpressionParser.parse", side_effect=failure), \
                 patch("expression_document.parse_papers", side_effect=failure), \
                 patch("apply_annotations.parse_papers", side_effect=failure), \
                 patch("apply_annotations.find_ast_occurrences", side_effect=failure), \
                 patch("expression_document.find_regex_occurrences", side_effect=failure), \
                 patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                 patch.object(apply_annotations, "scan_available_smglom", return_value=self.records), \
                 patch.object(sys, "argv", ["review_workflow.py", "--method", "hybrid", "--paper", str(paper),
                                           "--decisions", str(decisions)]), \
                 patch("builtins.input", side_effect=["division", "1", "a"]), redirect_stdout(io.StringIO()) as captured:
                review_workflow.main()
                stored = json.loads(decisions.read_text(encoding="utf-8"))
                validation = apply_annotations.validate_decisions(stored, self.records, paper)
                self.assertEqual(len(validation["valid"]), 1)
                self.assertEqual(apply_annotations.main(["--decisions", str(decisions), "--papers", str(paper),
                                                       "--check-conflicts"]), 0)
                self.assertEqual(apply_annotations.main(["--decisions", str(decisions), "--papers", str(paper),
                                                       "--output", str(output)]), 0)
            decision = stored[0]
            self.assertEqual((decision["method"], decision["matching_profile"]), ("hybrid", HYBRID_PROFILE))
            self.assertEqual(decision["arguments"], [r"\sqrt{x}", "y"])
            self.assertEqual(paper.read_bytes(), original)
            source = original.decode("utf-8")
            expected = source[:decision["start"]] + decision["semantic_suggestion"] + source[decision["end"]:]
            expected = apply_annotations.insert_required_modules(
                expected, {(decision["semantic_repository"], decision["semantic_module"])})
            self.assertEqual((output / paper.name).read_bytes(), expected.encode("utf-8"))
            self.assertIn("hybrid regex matching with lightweight structural analysis (no AST)", captured.getvalue())
            self.assertIn("Operator precedence and function arity are not established", captured.getvalue())
            self.assertIn("catalogue:", captured.getvalue())
            self.assertNotIn("\x1b", captured.getvalue())

    def test_hybrid_preview_default_decision_isolation_and_shared_scope_warnings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paper = root / "paper.tex"
            paper.write_text(r"$A=(B+C)+D$ $\frac{\sqrt{x}}{y}$ $\adivide{a}{b}$", encoding="utf-8")
            scopes = build_review_scopes(find_regex_review_matches(paper, self.patterns, method="hybrid"), (),
                                        include_structural=True)
            self.assertTrue(all(p["specificity"]["literal_tokens"] > 0 for s in scopes for p in s.match["patterns"]))
            self.assertTrue(all(r"\adivide" not in s.full_math_region for s in scopes))
            fraction = next(s for s in scopes if s.matched_source == r"\frac{\sqrt{x}}{y}")
            self.assertGreater(len(fraction.semantic_candidates), 1)
            scope = next(s for s in scopes if s.matched_source == "A=(B+C)")
            self.assertEqual(scope.precedence_confidence, "unknown")
            self.assertIn("confirm the complete scope", render_review_scope(scope))
            ast_file, regex_file = root / "review_results.json", root / "regex_review_results.json"
            ast_file.write_text("[]", encoding="utf-8")
            regex_file.write_text("[]", encoding="utf-8")
            before = (ast_file.read_bytes(), regex_file.read_bytes())
            entries = [p["entry"] for p in self.select("adivide", r"\frac{#1}{#2}")]
            with patch.object(review_workflow, "DECISION_FILE", ast_file), \
                 patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                 redirect_stdout(io.StringIO()) as captured:
                review_workflow.run_generic_review("division", entries, paper, method="hybrid", preview=True)
                self.assertFalse((root / "hybrid_review_results.json").exists())
                with patch("builtins.input", side_effect=["1", "a"]):
                    review_workflow.run_generic_review("division", entries, paper, method="hybrid")
            self.assertEqual((ast_file.read_bytes(), regex_file.read_bytes()), before)
            decision = json.loads((root / "hybrid_review_results.json").read_text(encoding="utf-8"))[0]
            regex = dict(decision, method="regex")
            regex.pop("matching_profile")
            legacy = {k: v for k, v in decision.items() if k not in {"method", "regex_pattern_id", "matching_profile"}}
            mixed = root / "mixed.json"
            review_workflow.save_decisions([decision, regex, legacy], mixed)
            self.assertEqual(len(json.loads(mixed.read_text(encoding="utf-8"))), 3)
            with self.assertRaisesRegex(ValueError, "separate batches"):
                apply_annotations.materialize_valid_decisions({"valid_matches": [(0, decision, None), (1, regex, None)]})
            self.assertIn("Preview mode: no decisions were written", captured.getvalue())

    def test_hybrid_validation_rejects_tampering_and_stale_source(self):
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory, "paper.tex")
            paper.write_text(r"$\frac{\sqrt{x}}{y}$", encoding="utf-8")
            decision = self.accepted_decision(paper, "adivide", r"\frac{#1}{#2}", "hybrid")
            for key, value in (("matching_profile", "old"), ("compiler_profile", "old"),
                               ("regex_pattern_id", "missing"), ("method", "ast"), ("method", "regex"),
                               ("semantic_repository", "unrelated"), ("semantic_module", "unrelated"),
                               ("semantic_macro", "unrelated"), ("arguments", ["y", r"\sqrt{x}"]),
                               ("argument_spans", [[1, 2], [2, 3]]), ("argument_slots", [2, 1]),
                               ("matched_expression", "different"), ("source_hash", "different"),
                               ("start", 0), ("end", 2), ("annotation_ready", False),
                               ("semantic_suggestion", r"\adivide{y}{x}"), ("decision", "rejected")):
                with self.subTest(field=key):
                    validation = apply_annotations.validate_decisions([dict(decision, **{key: value})], self.records, paper)
                    self.assertEqual(validation["valid"], [])
                    self.assertEqual(len(validation["stale"]) + len(validation["unverifiable"]), 1)
            missing = dict(decision)
            missing.pop("matching_profile")
            self.assertFalse(apply_annotations.validate_decisions([missing], self.records, paper)["valid"])
            paper.write_text(r"$\frac{\sqrt{z}}{y}$", encoding="utf-8")
            self.assertEqual(len(apply_annotations.validate_decisions([decision], self.records, paper)["stale"]), 1)
            paper.write_text(r"$\frac{a}{b}$ $\frac{\sqrt{x}}{y}$", encoding="utf-8")
            regex = self.accepted_decision(paper, "adivide", r"\frac{#1}{#2}")
            match = find_regex_review_matches(paper, self.select("adivide", r"\frac{#1}{#2}"), method="hybrid")[-1]
            hybrid = review_workflow.build_review_decision(match, match["regex_candidates"][0], match["classification"], paper)
            validation = apply_annotations.validate_decisions([regex, hybrid], self.records, paper)
            self.assertEqual(len(validation["valid"]), 2)

    def test_hybrid_unresolved_meanings_rejection_and_skip_remain_nonexecutable(self):
        with tempfile.TemporaryDirectory() as directory:
            paper, destination = Path(directory, "paper.tex"), Path(directory, "decisions.json")
            for expression, macro, answers in ((r"\sum_{i}{\frac{x}{y}}", "SumOver", ["m", "human meaning"]),
                                                (r"\sum_{i}{\frac{x}{y}}", "SumOver", ["u"]),
                                                (r"\frac{\sqrt{x}}{y}", "adivide", ["1", "r"]),
                                                (r"\frac{\sqrt{x}}{y}", "adivide", ["1", "s"])):
                paper.write_text("$" + expression + "$", encoding="utf-8")
                with self.subTest(action=answers[0]), \
                     patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                     patch("builtins.input", side_effect=answers), redirect_stdout(io.StringIO()):
                    review_workflow.run_generic_review("review", [p["entry"] for p in self.select(macro)], paper,
                                                      method="hybrid", decision_file=destination)
                decision = json.loads(destination.read_text(encoding="utf-8"))[-1]
                self.assertEqual(decision["method"], "hybrid")
                self.assertFalse(apply_annotations.validate_decisions([decision], self.records, paper)["valid"])
                if decision["decision"] == "unresolved":
                    self.assertIsNone(decision["semantic_suggestion"])
                    forged = dict(decision, decision="accepted", annotation_ready=True, semantic_macro=macro,
                                  semantic_suggestion="\\" + macro + "{i}{x}")
                    self.assertFalse(apply_annotations.validate_decisions([forged], self.records, paper)["valid"])

    def test_hybrid_nested_rendering_and_conflicts_reuse_existing_planner(self):
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory, "paper.tex")
            source = r"$\frac{\frac{a}{b}}{c}$"
            paper.write_text(source, encoding="utf-8")
            patterns = self.select("adivide", r"\frac{#1}{#2}")
            matches = find_regex_review_matches(paper, patterns, method="hybrid")
            decisions = [review_workflow.build_review_decision(m, m["regex_candidates"][0], m["classification"], paper)
                         for m in matches]
            validation = apply_annotations.validate_decisions(decisions, self.records, paper)
            self.assertEqual(len(validation["valid"]), 2)
            plan = apply_annotations.build_application_plan(source, apply_annotations.materialize_valid_decisions(validation))
            rendered, _, failures, count = apply_annotations.render_application_plan(source, plan)
            self.assertEqual((rendered, failures, count), (r"$\adivide{\adivide{a}{b}}{c}$", [], 2))
            competing = self.accepted_decision(paper, "compdivide", r"\frac{#1}{#2}", "hybrid")
            validation = apply_annotations.validate_decisions([decisions[0], competing], self.records, paper)
            plan = apply_annotations.build_application_plan(source, apply_annotations.materialize_valid_decisions(validation))
            self.assertEqual(len(plan["same_span_conflicts"]), 1)
            self.assertEqual(apply_annotations.render_application_plan(source, plan)[0], source)
            source = r"$a+b\cdot c$"
            paper.write_text(source, encoding="utf-8")
            plus = self.accepted_decision(paper, "aplus", r"\argsep{#1}{\mathbin{\maincomp+}}", "hybrid")
            times = self.accepted_decision(paper, "nattimes", r"\argsep{#1}{\mathbin{\maincomp\cdot}}", "hybrid")
            validation = apply_annotations.validate_decisions([plus, times], self.records, paper)
            plan = apply_annotations.build_application_plan(source, apply_annotations.materialize_valid_decisions(validation))
            self.assertEqual(len(plan["partial_overlap_conflicts"]), 1)
            self.assertEqual(apply_annotations.render_application_plan(source, plan)[0], source)
            self.assertEqual(paper.read_text(encoding="utf-8"), source)

    def test_hybrid_cli_dispatch_and_invalid_adapter_method(self):
        for method in ("regex", "hybrid"):
            with self.subTest(method=method), \
                 patch.object(sys, "argv", ["review_workflow.py", "--method", method, "--preview"]), \
                 patch("builtins.input", return_value="division"), \
                 patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                 patch.object(review_workflow, "run_generic_review") as run, redirect_stdout(io.StringIO()):
                review_workflow.main()
                self.assertEqual(run.call_args.kwargs["method"], method)
                self.assertTrue(run.call_args.kwargs["preview"])
        with self.assertRaisesRegex(ValueError, "regex or hybrid"):
            find_regex_review_matches("unused", self.patterns, method="unknown")

    def test_exact_expression_search_is_generic_repeated_and_preserves_ambiguity(self):
        cases = (r"\frac{a}{b}", r"\frac{1}{36}", r"\sqrt{x}", r"\sqrt[3]{x}", "x^2", "a+b")
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory, "paper.tex")
            for method in ("ast", "regex", "hybrid"):
                for query in cases:
                    with self.subTest(method=method, query=query):
                        source = "Before\n$" + query + "$\n$" + query + "$\nAfter"
                        paper.write_text(source, encoding="utf-8")
                        source = paper.read_bytes().decode("utf-8")
                        with patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                             patch("review_scope.build_review_scopes", wraps=build_review_scopes) as build, \
                             patch.object(review_workflow, "save_decisions") as save, redirect_stdout(io.StringIO()) as output:
                            count = review_workflow.run_generic_review(query, [], paper, method=method, preview=True,
                                                                      compact=True, decision_file=Path(directory, "review.json"))
                        self.assertGreater(count, 0)
                        save.assert_not_called()
                        matches = build.call_args.args[0]
                        self.assertEqual(len({(m["source_start"], m["source_end"]) for m in matches}), 2)
                        self.assertTrue(all(source[m["source_start"]:m["source_end"]] == query for m in matches))
                        self.assertIn("Query mode: exact source expression", output.getvalue())
                        if query.startswith(r"\frac"):
                            scopes = build_review_scopes(matches, (), include_structural=True)
                            self.assertTrue(all(len(s.semantic_candidates) > 1 for s in scopes))

    def test_expression_queries_do_not_normalize_or_match_partial_tokens(self):
        from expression_document import find_source_expression_spans
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory, "paper.tex")
            paper.write_text(r"$xy$ $a+b$ $\fraction{u}{v}$ % $\frac{x}{y}$", encoding="utf-8")
            for query in ("x", "a + b", r"\frac", r"\frac{x}{y}"):
                self.assertEqual(find_source_expression_spans(paper, query), [])
            for method in ("ast", "regex", "hybrid"):
                with self.subTest(method=method), \
                     patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                     redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(review_workflow.run_generic_review("a + b", [], paper, method=method,
                                                                       preview=True, compact=True), 0)
                    self.assertEqual(review_workflow.run_generic_review("a + b", [p["entry"] for p in self.select("aplus")],
                                                                       paper, method=method, preview=True, compact=True), 0)
                self.assertIn("preserve spelling and whitespace", output.getvalue())

    def test_nested_expression_search_explains_pure_regex_limits_without_ast_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory, "paper.tex")
            query = r"\frac{\sqrt{x}}{y}"
            paper.write_text("$" + query + "$", encoding="utf-8")
            failure = AssertionError("AST fallback invoked")
            for method in ("regex", "hybrid"):
                with self.subTest(method=method), \
                     patch("expression_document.parse_papers", side_effect=failure), \
                     patch("expression_document.find_ast_occurrences", side_effect=failure), \
                     patch("expression_parser.ExpressionParser.parse", side_effect=failure), \
                     patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                     redirect_stdout(io.StringIO()) as output:
                    count = review_workflow.run_generic_review(query, [], paper, method=method, preview=True, compact=True)
                self.assertEqual(count > 0, method == "hybrid")
                if method == "regex":
                    self.assertIn("Exact source occurs at 1 mathematical location", output.getvalue())
                    self.assertIn("no fallback was used", output.getvalue())

    def test_ast_macro_search_uses_all_actual_notation_variants(self):
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory, "paper.tex")
            paper.write_text(r"$a/b$ $\frac{x}{y}$", encoding="utf-8")
            entries = [p["entry"] for p in self.select("adivide")]
            with patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                 patch("review_scope.build_review_scopes", wraps=build_review_scopes) as build, redirect_stdout(io.StringIO()):
                review_workflow.run_generic_review("adivide", entries, paper, preview=True, compact=True)
            self.assertEqual({m["source_expression"] for m in build.call_args.args[0]}, {"a/b", r"\frac{x}{y}"})

    def test_exact_expression_decisions_keep_raw_offsets_and_apply_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paper = root / "paper.tex"
            query = r"\frac{a}{b}"
            original = ("Before α\r\n$" + query + "$\r\nAfter\n").encode("utf-8")
            for method in ("ast", "regex", "hybrid"):
                with self.subTest(method=method):
                    paper.write_bytes(original)
                    destination = root / (method + ".json")
                    with patch.object(review_workflow, "scan_available_smglom", return_value=self.records), \
                         patch("builtins.input", side_effect=["1", "a"]), redirect_stdout(io.StringIO()):
                        review_workflow.run_generic_review(query, [], paper, method=method, compact=True,
                                                          range_selection=False, decision_file=destination)
                    decision = json.loads(destination.read_text(encoding="utf-8"))[0]
                    source = original.decode("utf-8")
                    self.assertEqual(source[decision["start"]:decision["end"]], query)
                    validated = apply_annotations.validate_decisions([decision], self.records, paper)
                    self.assertEqual(len(validated["valid"]), 1)
                    output = root / (method + "-out")
                    apply_annotations.prepare_output_folder(paper, output)
                    apply_annotations.apply_annotations(apply_annotations.materialize_valid_decisions(validated), output_dir=output)
                    expected = source[:decision["start"]] + decision["semantic_suggestion"] + source[decision["end"]:]
                    expected = apply_annotations.insert_required_modules(expected, {(decision["semantic_repository"], decision["semantic_module"])})
                    self.assertEqual((output / paper.name).read_bytes(), expected.encode("utf-8"))
                    self.assertEqual(paper.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
