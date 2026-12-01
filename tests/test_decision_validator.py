import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import apply_annotations as decision_validator
import validate_decisions


from ast_test_helpers import development_catalogue


@development_catalogue
class TestDecisionValidator(unittest.TestCase):
    def test_replacement_is_revalidated_against_current_candidate_and_arguments(self):
        import review_workflow
        from expression_document import parse_papers, find_ast_occurrences
        from notation_catalog import build_expression_config
        from smglom_notation_extractor import scan_available_smglom
        records = scan_available_smglom(quiet=True)
        config = build_expression_config(records=records)
        candidate = next(c for c in review_workflow.find_generic_candidates(r"\frac", records)
                         if c["macro"] == "adivide")
        with tempfile.TemporaryDirectory() as directory:
            paper = Path(directory) / "paper.tex"
            original = r"$\frac{a}{b}$"
            paper.write_text(original, encoding="utf-8")
            rule = dict(candidate["classification"], expression_config=config)
            match, = find_ast_occurrences(parse_papers(paper, config), rule, config, candidate)
            accepted = review_workflow.build_review_decision(match, candidate, rule, paper)
            self.assertEqual(len(decision_validator.validate_decisions([accepted], records, paper)["valid"]), 1)
            for status in ("rejected", "skipped", None):
                with self.subTest(status=status):
                    unaccepted = dict(accepted, decision=status)
                    report = decision_validator.validate_decisions([unaccepted], records, paper)
                    self.assertEqual(decision_validator.materialize_valid_decisions(report), [])
            for replacement in (r"\adivide{changed}{b}", r"\unlistedMacro{a}{b}", None):
                with self.subTest(replacement=replacement):
                    altered = dict(accepted, semantic_suggestion=replacement)
                    report = decision_validator.validate_decisions([altered], records, paper)
                    self.assertFalse(report["valid"])
                    self.assertEqual(decision_validator.materialize_valid_decisions(report), [])
                    self.assertIn("replacement does not match", report["unverifiable"][0][2])
            missing = dict(accepted, semantic_macro="unlistedMacro")
            report = decision_validator.validate_decisions([missing], records, paper)
            self.assertFalse(report["valid"])
            self.assertIn("semantic candidate not found", report["unverifiable"][0][2])
            self.assertEqual(paper.read_text(encoding="utf-8"), original)

    def test_requested_command_entry_point_uses_safe_validator(self):
        self.assertIs(validate_decisions.main, decision_validator.validate_main)

    def test_current_and_stale_decisions_are_partitioned_without_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            papers = Path(directory)
            paper = papers / "paper.tex"
            decisions = [
                {
                    "visible_symbol": "-", "semantic_macro": "aminus",
                    "semantic_module": "arithmetics", "file": "paper.tex",
                    "line": 1, "column": 2, "matched_expression": "a-b",
                    "start": 1, "end": 4, "source_hash": hashlib.sha256(b"a-b").hexdigest(),
                },
                {
                    "visible_symbol": "-", "semantic_macro": "aminus",
                    "semantic_module": "arithmetics", "file": "paper.tex",
                    "line": 2, "column": 1, "start": 6, "end": 21,
                    "matched_expression": "guess-and-check",
                },
            ]
            candidate = {
                "macro": "aminus", "module": "arithmetics",
                "repository": "arithmetics", "classification": {"pattern_type": "sequence"},
            }
            current_match = {
                "file": paper, "line": 1, "column": 2,
                "matched_expression": "a-b", "source_expression": "a-b",
                "source_start": 1, "source_end": 4,
            }
            with patch.object(
                decision_validator, "find_generic_candidates", return_value=[candidate]
            ), patch.object(
                decision_validator, "find_ast_occurrences", return_value=[current_match]
            ):
                report = decision_validator.validate_decisions(
                    decisions, records=[], papers_dir=papers
                )
            self.assertEqual([index for index, _ in report["valid"]], [0])
            self.assertEqual([index for index, _ in report["stale"]], [1])
            self.assertEqual(report["unverifiable"], [])

    def test_removal_requires_exact_confirmation_and_creates_backup(self):
        decisions = [{"id": 1}, {"id": 2}, {"id": 3}]
        with tempfile.TemporaryDirectory() as directory:
            decision_file = Path(directory) / "review_results.json"
            original = json.dumps(decisions)
            decision_file.write_text(original, encoding="utf-8")

            changed = decision_validator.remove_stale_decisions(
                decisions, [1], decision_file, "yes"
            )
            self.assertFalse(changed)
            self.assertEqual(decision_file.read_text(encoding="utf-8"), original)
            self.assertFalse(Path(str(decision_file) + ".bak").exists())

            changed = decision_validator.remove_stale_decisions(
                decisions, [1], decision_file, "REMOVE"
            )
            self.assertTrue(changed)
            self.assertEqual(
                json.loads(decision_file.read_text(encoding="utf-8")),
                [{"id": 1}, {"id": 3}],
            )
            self.assertEqual(
                json.loads(Path(str(decision_file) + ".bak").read_text(encoding="utf-8")),
                decisions,
            )


if __name__ == "__main__":
    unittest.main()
