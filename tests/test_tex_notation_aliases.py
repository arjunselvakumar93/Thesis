from contextlib import redirect_stdout
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


PROJECT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_DIR / "src"
sys.path.insert(0, str(SRC_DIR))


import review_workflow
from ast_test_helpers import scan_rule as find_notation_occurrences, default_config
from smglom_notation_extractor import SMGLOM_REPOSITORIES, scan_repository
from expression_parser import (
    canonicalize_tex_notation,
    get_equivalent_tex_notations,
)
from notation_catalog import build_catalog, search_catalog


from ast_test_helpers import development_catalogue


@development_catalogue
class TestTexNotationAliases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = scan_repository("mv", SMGLOM_REPOSITORIES["mv"])
        cls.canonical_candidate = next(
            candidate
            for candidate in review_workflow.find_generic_candidates(r"\ne", cls.records)
            if candidate["macro"] == "notequal"
        )

    def test_default_spellings_remain_distinct(self):
        self.assertEqual(canonicalize_tex_notation(r"\ne"), r"\ne")
        self.assertEqual(canonicalize_tex_notation(r"\neq"), r"\neq")
        self.assertEqual(get_equivalent_tex_notations(r"\ne"), [r"\ne"])
        self.assertEqual(get_equivalent_tex_notations(r"\neq"), [r"\neq"])
        self.assertEqual(get_equivalent_tex_notations("+"), ["+"])

    def test_project_alias_is_generic_bidirectional_and_opt_in(self):
        aliases = {"<custom-op>": r"\times"}
        self.assertEqual(get_equivalent_tex_notations("<custom-op>"), ["<custom-op>"])
        self.assertEqual(set(get_equivalent_tex_notations("<custom-op>", aliases)),
                         {"<custom-op>", r"\times"})
        self.assertEqual(canonicalize_tex_notation("<custom-op>", aliases), r"\times")
        self.assertNotIn("semantic", json.dumps(aliases))

    def test_configured_alias_cannot_change_catalogue_authority(self):
        records = scan_repository("arithmetics", SMGLOM_REPOSITORIES["arithmetics"])
        default = build_catalog(records)
        configured = build_catalog(records, {"notation_aliases": {"*": r"\times"}})
        self.assertFalse(any(item.get("macro") and "*" in item.get("variants", ())
                             for item in default))
        matches = [item for item in search_catalog(configured, "*")
                   if item.get("macro") and item.get("visible") == r"\times"]
        self.assertEqual(matches, [])
        self.assertEqual(configured, default)

    def test_lookup_requires_a_declared_spelling(self):
        canonical = next(
            item for item in review_workflow.find_generic_candidates(r"\ne", self.records)
            if item["macro"] == "notequal"
        )
        alias = review_workflow.find_generic_candidates(r"\neq", self.records)
        self.assertEqual(alias, [])
        self.assertIsNotNone(canonical["record"])
        self.assertEqual(canonical["classification"]["operator"], r"\ne")

    def test_opt_in_structural_fixture_preserves_alias_source_spans(self):
        source = (
            r"$a \ne 0$" + "\n"
            r"$a \neq 0$" + "\n"
            r"$A \neq b$" + "\n"
            r"$x^2 \neq y^2$" + "\n"
            r"$\frac{a}{b} \neq 0$" + "\n"
            r"$a+b \neq c-d$" + "\n"
            r"$a \neq$ and $\neq b$" + "\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory) / "paper.tex"
            paper.write_text(source, encoding="utf-8")
            default_matches = find_notation_occurrences(self.canonical_candidate["classification"], directory)
            self.assertEqual(len(default_matches), 1)
            fixture = dict(default_config(), notation_aliases={r"\neq": r"\ne"})
            rule = dict(self.canonical_candidate["classification"], expression_config=fixture)
            matches = find_notation_occurrences(rule, directory)

        self.assertEqual(len(matches), 6)
        self.assertEqual(
            [match["matched_visible_notation"] for match in matches],
            [r"\ne", r"\neq", r"\neq", r"\neq", r"\neq", r"\neq"],
        )
        self.assertEqual(
            [match["arguments"] for match in matches],
            [
                ["a", "0"], ["a", "0"], ["A", "b"],
                ["x^2", "y^2"], [r"\frac{a}{b}", "0"],
                ["a+b", "c-d"],
            ],
        )
        self.assertEqual(matches[1]["matched_expression"], r"a \neq 0")
        self.assertEqual(
            len({(match["line"], match["column"], match["matched_expression"])
                 for match in matches}),
            len(matches),
        )

    def test_review_stores_declared_spelling_and_semantic_macro(self):
        self.assertEqual(review_workflow.find_generic_candidates(r"\neq", self.records), [])
        source = r"$a \ne 0$" + "\n"
        candidate = next(
            item for item in review_workflow.find_generic_candidates(r"\ne", self.records)
            if item["macro"] == "notequal"
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paper = root / "paper.tex"
            paper.write_text(source, encoding="utf-8")
            decision_file = root / "decisions" / "review_results.json"
            with redirect_stdout(io.StringIO()), patch.object(review_workflow, "DECISIONS_DIR", decision_file.parent), \
                 patch.object(review_workflow, "DECISION_FILE", decision_file), \
                 patch.object(review_workflow, "choose_candidate", return_value=candidate), \
                 patch.object(review_workflow, "ask_for_decision", return_value="accepted"):
                self.assertEqual(
                    review_workflow.run_generic_review(r"\ne", [candidate], root), 1
                )

            stored = json.loads(decision_file.read_text(encoding="utf-8"))

        self.assertEqual(stored[0]["visible_symbol"], r"\ne")
        self.assertEqual(stored[0]["semantic_macro"], "notequal")
        self.assertEqual(stored[0]["arguments"], ["a", "0"])
        self.assertEqual(stored[0]["matched_expression"], r"a \ne 0")
        self.assertEqual(stored[0]["semantic_suggestion"], r"\notequal{a}{0}")


if __name__ == "__main__":
    unittest.main()
