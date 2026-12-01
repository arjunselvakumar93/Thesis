"""Print a concise, reproducible status report for the annotation project."""

import argparse
import json
from pathlib import Path
import unittest

from evaluate_workflow import EVALUATION_DIR, evaluate
from notation_catalog import build_catalog, catalog_statistics
from smglom_dependencies import dependency_report
from smglom_notation_extractor import scan_available_smglom


ROOT = Path(__file__).resolve().parents[1]
SUMMARY_FILE = EVALUATION_DIR / "evaluation_summary.json"


def _test_count():
    return unittest.defaultTestLoader.discover(str(ROOT / "tests")).countTestCases()


def collect_status():
    dependencies = dependency_report()
    records = scan_available_smglom(quiet=True)
    catalogue = build_catalog(records)
    stats = catalog_statistics(catalogue)
    evaluation, _, _ = evaluate(apply=False)
    previous = (json.loads(SUMMARY_FILE.read_text(encoding="utf-8"))
                if SUMMARY_FILE.exists() else {})
    application = previous.get("application", evaluation["application"])
    return {
        "tests": {"discovered": _test_count()},
        "repositories": {
            "installed": dependencies["available_repositories"],
            "referenced": dependencies["referenced_repositories"],
            "missing": sorted(dependencies["missing_repositories"]),
        },
        "catalogue": stats,
        "real_paper": {
            "math_regions": evaluation["math_region_extraction"]["total_extracted"],
            "structural_parser": evaluation["structural_parser"],
            "notation_recognition": evaluation["notation_recognition"],
            "semantic_candidate_coverage": evaluation["semantic_candidate_coverage"],
            "annotation_ready_coverage": evaluation["annotation_ready_coverage"],
            "gold": evaluation["gold"],
            "semantic_ranking": evaluation.get("semantic_ranking"),
        },
        "decisions": evaluation["review"],
        "application": application,
        "capabilities": {"catalogue_entries": len(catalogue),
                         "annotation_ready": stats["annotation_ready_entries"],
                         "missing_or_unsupported": stats["grammar_unsupported"]},
    }


def display_status(status):
    paper, decisions, application = status["real_paper"], status["decisions"], status["application"]
    total = paper["math_regions"]
    print("PROJECT STATUS\n==============")
    print(f"\nTests\n-----\nDiscovered: {status['tests']['discovered']}")
    print("\nRepositories\n------------")
    print("Installed: " + ", ".join(status["repositories"]["installed"]))
    print("Missing referenced: " + ", ".join(status["repositories"]["missing"]))
    print("\nCatalogue\n---------")
    print(f"Records: {status['catalogue']['entries']}")
    print(f"Classified: {status['catalogue']['classified']}")
    print(f"Grammar-supported: {status['catalogue']['grammar_supported']}")
    print(f"Annotation-ready: {status['catalogue']['annotation_ready_entries']}")
    print("\nReal paper\n----------")
    parsed = paper["structural_parser"]
    print(f"Math regions: {total}")
    print(f"Parsed: {parsed['parsed']}/{total} ({parsed['coverage_percent']}%)")
    for label, key in (("Notation recognition", "notation_recognition"),
                       ("Semantic candidates", "semantic_candidate_coverage"),
                       ("Annotation-ready", "annotation_ready_coverage")):
        item = paper[key]
        print(f"{label}: {item['regions']}/{total} ({item['coverage_percent']}%)")
    print("\nDecisions\n---------")
    print(f"Stored: {decisions['stored_decisions']}")
    print(f"Current: {decisions['validated_current']}")
    print(f"Stale: {decisions['stale']}")
    print(f"Unverifiable: {decisions['unverifiable']}")
    print("\nApplication\n-----------")
    print(f"Eligible: {application.get('eligible_current_decisions', application.get('validated_current', 0))}")
    print(f"Conflicts: {application.get('same_span_conflicts', 0) + application.get('partial_overlap_conflicts', 0)}")
    print(f"Rendered: {application.get('successfully_rendered_decisions', application.get('applied', 0))}")
    print(f"Failures: {application.get('failed', 0)}")
    print("Original sources unchanged: " + ("yes" if application.get("original_sources_unchanged") else "no"))
    print("\nCapabilities\n------------")
    for key, value in status["capabilities"].items():
        print(f"{key}: {value}")
    ranking = paper.get("semantic_ranking")
    if ranking:
        print("\nSemantic ranking\n----------------")
        print(f"Gold top-1 recall: {ranking['top_1_recall_percent']}%")
        print(f"Gold top-3 recall: {ranking['top_3_recall_percent']}%")
        print(f"Gold MRR: {ranking['mean_reciprocal_rank']}")


def display_feature_summary(status):
    """Concise read-only presentation status assembled from existing reports."""
    display_status(status)
    unicode_path = EVALUATION_DIR / "unicode_stress_results.json"
    general_path = EVALUATION_DIR / "generalization_final.json"
    print("\nFeature summary\n--------------")
    print("Parser: LaTeX and Unicode source-preserving structural parsing available")
    print("Review: semantic candidates first; structural fallback otherwise")
    print("Semantics: metadata-driven; structural recognition does not imply meaning")
    print("Application: validated source-span application to copied documents")
    if unicode_path.exists():
        report = json.loads(unicode_path.read_text(encoding="utf-8-sig"))
        counts = report.get("counts", {})
        print(f"Unicode stress: {report.get('total', 0)} total; "
              f"{counts.get('FULLY_STRUCTURED', 0)} fully structured; "
              f"{counts.get('OPAQUE_PRESERVED', 0)} opaque-preserved; "
              f"{counts.get('UNSUPPORTED', 0)} unsupported")
    if general_path.exists():
        report = json.loads(general_path.read_text(encoding="utf-8-sig"))
        total = report.get("total", report.get("expressions", 0))
        if isinstance(total, list):
            total = len(total)
        print(f"Generalization report: available ({total} cases recorded)")
    print("Known limitations: bounded TeX grammar, incomplete local SMGloM repositories, "
          "and no semantic claim for structurally recognized unknown notation")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--metrics", type=Path, help="Write the same current status as JSON")
    parser.add_argument("--feature-summary", action="store_true",
                        help="Show concise parser, review, evaluation, and limitation status")
    args = parser.parse_args(argv)
    status = collect_status()
    if args.metrics:
        args.metrics.parent.mkdir(parents=True, exist_ok=True)
        args.metrics.write_text(json.dumps(status, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(status, indent=2))
    elif args.feature_summary:
        display_feature_summary(status)
    else:
        display_status(status)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
