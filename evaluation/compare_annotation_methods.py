"""Reproduce observational AST/regex/hybrid results; no verified accuracy labels."""

import ast
from collections import Counter, defaultdict
import gc
import hashlib
import json
from pathlib import Path
import platform
import shutil
from statistics import median
import sys
from time import perf_counter
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from evaluate_generalization import DEFAULT_FIXTURE
from evaluate_workflow import _candidate_matches
from expression_document import (extract_math_regions, parse_math_regions,
                                 find_regex_occurrences, find_hybrid_occurrences,
                                 find_regex_review_matches, HYBRID_PROFILE)
from expression_parser import NotationRegistry
from notation_catalog import REGEX_PROFILE, annotation_candidates, build_catalog, build_expression_config, compile_regex_catalog
from smglom_notation_extractor import scan_available_smglom

REPORT = ROOT / "evaluation" / "annotation_method_comparison.json"
METHODS = ("regex", "hybrid", "ast")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def timing(values):
    return {"runs": len(values), "seconds": values, "median": median(values), "minimum": min(values), "maximum": max(values)}


def match(method, source, path, patterns, candidates, registry, regions):
    rows, failures, argument_errors, parsing_seconds = [], [], None, 0.0
    if method == "ast":
        started = perf_counter()
        parsed = parse_math_regions(source, registry, path)
        parsing_seconds = perf_counter() - started
        assert [(r.start, r.end) for r in parsed] == [(r["start"], r["start"] + len(r["text"])) for r in regions]
        for number, region in enumerate(parsed, 1):
            if region.tree is None:
                failures.append({"region": number, "error": region.error})
                continue
            for item in _candidate_matches(region, candidates, registry):
                assert source[item["source_start"]:item["source_end"]] == item["raw_source"]
                rows.append((number, item["source_start"], item["source_end"], tuple(item["arguments"]),
                             tuple(item.get(k) for k in ("repository", "module", "macro")), True))
    else:
        matcher = find_regex_occurrences if method == "regex" else find_hybrid_occurrences
        occurrences = matcher(source, patterns, path)
        argument_errors = 0
        for item in occurrences:
            assert source[item["start"]:item["end"]] == item["matched_source"]
            argument_errors += sum(source[a:b] != argument for argument, (a, b) in zip(item["arguments"], item["argument_spans"]))
            for pattern in item["patterns"]:
                rows.append((item["region"], item["start"], item["end"], tuple(item["arguments"]),
                             tuple(pattern["provenance"].get(k) for k in ("repository", "module", "macro")),
                             pattern["status"] == "annotation-capable"))
    return {"rows": list(dict.fromkeys(rows)), "parse_failures": failures,
            "argument_span_errors": argument_errors, "parsing_seconds": parsing_seconds}


def scopes(rows):
    result = defaultdict(lambda: {"identities": set(), "arguments": set()})
    for _, start, end, arguments, identity, _ in rows:
        result[start, end]["identities"].add(identity)
        result[start, end]["arguments"].add(arguments)
    return result


def coverage(rows):
    grouped = scopes(rows)
    return {"regions": len({r[0] for r in rows}), "unique_spans": len(grouped),
            "candidate_span_associations": len({(r[1], r[2], r[4]) for r in rows}),
            "candidate_binding_associations": len({r[1:5] for r in rows}),
            "ambiguous_scopes": sum(len(v["identities"]) > 1 or len(v["arguments"]) > 1 for v in grouped.values()),
            "candidate_count_distribution": dict(sorted(Counter(len(v["identities"]) for v in grouped.values()).items()))}


def complexity():
    """Physical source-line partition, including shared branches, not a complexity score."""
    exclusive = {
        "expression_parser": {"Token", "unicode_script", "tokenize", "ParseError", "Expression", "ExpressionParser"},
        "expression_annotation": {"semantic_ancestors", "proposal_eligibility", "match_classification", "match_candidate", "match_ast"},
        "expression_document": {"ParsedRegion", "parse_math_regions", "_rebase_tree", "_alignment_row_spans", "_parse_alignment", "parse_papers", "find_ast_occurrences", "find_structural_occurrences"},
        "notation_catalog": {"match_adapter_expression"},
    }
    modules = (*exclusive, "smglom_notation_extractor", "review_scope", "review_workflow", "apply_annotations")
    per_file, imports = {}, set()
    for module in modules:
        source = (ROOT / "src" / (module + ".py")).read_text(encoding="utf-8")
        tree = ast.parse(source)
        buckets = defaultdict(set)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                name = node.name
                bucket = ("ast" if name in exclusive.get(module, set()) else
                          "regex" if name == "find_regex_occurrences" else
                          "hybrid" if name in {"_hybrid_argument", "_hybrid_match", "find_hybrid_occurrences"} else
                          "regex_hybrid_shared" if name in {"_regex_literal", "compile_regex_catalog", "_find_notation_occurrences", "find_regex_review_matches"} else None)
                if bucket:
                    buckets[bucket].update(range(min([node.lineno] + [d.lineno for d in node.decorator_list]), node.end_lineno + 1))
                if name == "_find_notation_occurrences":
                    for branch in ast.walk(node):
                        if isinstance(branch, ast.If) and ast.unparse(branch.test) in {"hybrid", "not hybrid"}:
                            for side, statements in (("hybrid", branch.body), ("regex", branch.orelse)):
                                if ast.unparse(branch.test) == "not hybrid":
                                    side = "regex" if side == "hybrid" else "hybrid"
                                if statements:
                                    lines = set(range(statements[0].lineno, statements[-1].end_lineno + 1))
                                    buckets[side].update(lines)
                                    buckets["regex_hybrid_shared"].difference_update(lines)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(n.name.split(".")[0] for n in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
        assigned = set().union(*buckets.values())
        buckets["shared_or_unattributed"].update(set(range(1, len(source.splitlines()) + 1)) - assigned)
        assert sum(map(len, buckets.values())) == len(source.splitlines())
        per_file[module] = {key: len(value) for key, value in buckets.items()}
    local = {p.stem for p in (ROOT / "src").glob("*.py")}
    return {"definition": "Physical lines in eight runtime modules; shared branch bodies are assigned separately. This is source ownership, not algorithmic complexity or a standalone implementation size.",
            "per_file": per_file, "totals": dict(sum((Counter(v) for v in per_file.values()), Counter())),
            "external_python_imports": sorted(imports - local - sys.stdlib_module_names)}


def main():
    preserved = {p: hashlib.sha256(p.read_bytes()).hexdigest() for folder in ("src", "tests", "papers", "decisions", "output", "evaluation")
                 for p in (ROOT / folder).rglob("*") if p.is_file() and p != REPORT and "__pycache__" not in p.parts and p.suffix != ".pyc"}
    manifest = json.loads((ROOT / "evaluation/corpus.json").read_text(encoding="utf-8"))
    paths, legacy_labels = [], []
    for document in manifest["documents"]:
        if document.get("enabled", True):
            target = (ROOT / "evaluation" / document["path"]).resolve()
            paths.extend([target] if target.is_file() else sorted(target.rglob("*.tex")))
            labels = json.loads((ROOT / "evaluation" / document["gold"]).read_text(encoding="utf-8-sig"))
            legacy_labels.append({"file": document["gold"], "rows": len(labels), "argument_labels": sum("expected_arguments" in r for r in labels),
                                  "exact_spans": sum(isinstance(r.get("start"), int) and isinstance(r.get("end"), int) for r in labels),
                                  "reviewer_metadata": sum(any(k in r for k in ("reviewer", "annotator", "verified_by", "verified_at")) for r in labels)})
    paths = list(dict.fromkeys(paths + sorted((ROOT / "papers").rglob("*.tex")) + [DEFAULT_FIXTURE]))
    raw_config = json.loads((ROOT / "expression-config.example.json").read_text(encoding="utf-8-sig"))
    setup = defaultdict(list)
    for run in range(6):
        start = perf_counter(); records = scan_available_smglom(quiet=True); entries = build_catalog(records)
        loaded = perf_counter() - start
        start = perf_counter(); patterns = compile_regex_catalog(entries); compiled = perf_counter() - start
        start = perf_counter(); registry = NotationRegistry.from_config(build_expression_config(raw_config, records)); candidates = annotation_candidates(entries)
        configured = perf_counter() - start
        if run:
            for name, value in zip(("catalogue_loading", "regex_compilation", "ast_configuration_and_candidate_preparation"), (loaded, compiled, configured)):
                setup[name].append(value)
    documents, example_pool = [], []
    for path in paths:
        source = path.read_bytes().decode("utf-8")
        regions = extract_math_regions(source)
        outputs = {method: match(method, source, path, patterns, candidates, registry, regions) for method in METHODS}
        elapsed, parsed = defaultdict(list), defaultdict(list)
        for run in range(5):
            for method in METHODS[run % 3:] + METHODS[:run % 3]:
                start = perf_counter(); current = match(method, source, path, patterns, candidates, registry, regions); seconds = perf_counter() - start
                elapsed[method].append(seconds); parsed[method].append(current.pop("parsing_seconds"))
                assert current == {k: v for k, v in outputs[method].items() if k != "parsing_seconds"}
        measurements, capable = {}, {}
        for method in METHODS:
            gc.collect(); tracemalloc.start()
            match(method, source, path, patterns, candidates, registry, regions)
            _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
            result = outputs[method]
            capable[method] = [r for r in result["rows"] if r[-1]]
            review_rows = capable[method] if method == "ast" else [
                (item["region"], item["source_start"], item["source_end"], tuple(item["arguments"]),
                 tuple(candidate.get(k) for k in ("repository", "module", "macro")), True)
                for item in find_regex_review_matches(path, patterns, method=method) for candidate in item["regex_candidates"]]
            assert set(review_rows) <= set(capable[method])
            measurements[method] = {"matching_seconds": timing(elapsed[method]), "ast_parsing_seconds": timing(parsed[method]) if method == "ast" else None,
                                    "all_reported_hypotheses": coverage(result["rows"]), "annotation_capable": coverage(capable[method]),
                                    "review_eligible": coverage(review_rows),
                                    "parse_failures": result["parse_failures"], "argument_span_errors": result["argument_span_errors"],
                                    "python_traced_peak_bytes": peak, "output_sha256": digest({k: v for k, v in result.items() if k != "parsing_seconds"})}
        name = str(path.relative_to(ROOT)).replace("\\", "/")
        documents.append({"file": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "math_regions": len(regions),
                          "partition": "development; previously inspected or regression-tested", "methods": measurements})
        grouped = {m: scopes(capable[m]) for m in METHODS}
        for number, region in enumerate(regions, 1):
            base, finish = region["start"], region["start"] + len(region["text"])
            for span in sorted(set().union(*(set(v) for v in grouped.values())) | {(base, finish)}):
                if base <= span[0] < span[1] <= finish:
                    example_pool.append({"file": name, "region": number, "region_expression": source[base:finish], "span": span, "source": source[slice(*span)],
                                         "preceding_character": source[:span[0]].rstrip()[-1:], "following_character": source[span[1]:].lstrip()[:1],
                                         "methods": {m: {"identities": sorted(grouped[m][span]["identities"]), "arguments": sorted(grouped[m][span]["arguments"])} for m in METHODS if span in grouped[m]},
                                         "region_candidate_methods": [m for m in METHODS if any(r[0] == number for r in capable[m])],
                                         "full_region": span == (base, finish), "ast_parse_failed": any(r["region"] == number for r in outputs["ast"]["parse_failures"])})
        print(name, len(regions), {m: round(median(elapsed[m]), 4) for m in METHODS}, flush=True)
    selectors = {
        "regex_scope_in_ast_failed_region": lambda e: "regex" in e["methods"] and "ast" not in e["methods"] and e["ast_parse_failed"],
        "ast_full_scope_missed_by_regex": lambda e: "ast" in e["methods"] and "regex" not in e["methods"] and e["full_region"],
        "hybrid_nested_scope_missed_by_regex": lambda e: "hybrid" in e["methods"] and "regex" not in e["methods"] and e["source"].lstrip().startswith("\\") and any("{" in a or "(" in a for args in e["methods"]["hybrid"]["arguments"] for a in args),
        "regex_script_boundary_withheld_by_hybrid": lambda e: "regex" in e["methods"] and "hybrid" not in e["methods"] and (e["preceding_character"] in {"_", "^"} or e["following_character"] in {"_", "^"}),
        "ast_full_scope_missed_by_hybrid": lambda e: "ast" in e["methods"] and "hybrid" not in e["methods"] and e["full_region"],
        "all_three_ambiguous": lambda e: len(e["methods"]) == 3 and all(len(v["identities"]) > 1 for v in e["methods"].values()),
        "no_annotation_candidates_from_any_method": lambda e: not e["region_candidate_methods"] and e["full_region"] and e["source"].lstrip().startswith("\\"),
    }
    assert all(hashlib.sha256(p.read_bytes()).hexdigest() == value for p, value in preserved.items())
    report = {"status": "observational development evaluation; human verification required", "python": platform.python_version(), "platform": platform.platform(),
              "methodology": ["Identical source bytes, extracted regions, real catalogue and AST configuration; no history or gold-guided ranking.",
                              "One warm-up per method/document, five rotated measured runs; loading and compilation excluded from matching.",
                              "AST includes parsing and production candidate eligibility; regex/hybrid all-hypothesis counts also include recognition-only patterns. Primary comparison uses annotation-capable spans.",
                              "Review-eligible coverage is measured separately, outside matching timings. Regex/hybrid use the shared adapter's region-level semantic-markup protection; AST retains its node-level production eligibility. Their raw/review stages must not be conflated.",
                              "Matching includes normalization to common measurement records; hashing is outside timed sections.",
                              "Peak memory is one separate tracemalloc run per method/document, incremental Python allocations, not total process/native memory.",
                              "Exact source-slice assertions check internal consistency, not structural accuracy. AST evaluation arguments are normalized by the existing evaluator.",
                              "No document is established unseen; no independently verified or exhaustive target scopes/identities are available. No accuracy metric is computed."],
              "profiles": {"regex": REGEX_PROFILE, "hybrid": HYBRID_PROFILE}, "configuration_sha256": digest(raw_config), "catalogue_sha256": digest(entries),
              "catalogue": {"entries": len(entries), "regex_hybrid_statuses": dict(Counter(p["status"] for p in patterns)),
                            "unsupported_reasons": dict(Counter(r for p in patterns if not p["regex"] for r in p["reasons"])),
                            "ast_grammar_supported": sum(bool(e["classification"].get("grammar_supported")) for e in entries), "ast_annotation_candidates": len(candidates)},
              "setup_seconds": {k: timing(v) for k, v in setup.items()}, "legacy_labels": legacy_labels,
              "verified_accuracy_metrics": None, "semantic_ranking_accuracy": None, "unseen_generalization": None,
              "aggregate_annotation_capable": {m: {k: sum(d["methods"][m]["annotation_capable"][k] for d in documents)
                                                   for k in ("regions", "unique_spans", "candidate_span_associations", "candidate_binding_associations", "ambiguous_scopes")} for m in METHODS},
              "aggregate_review_eligible": {m: {k: sum(d["methods"][m]["review_eligible"][k] for d in documents)
                                                for k in ("regions", "unique_spans", "candidate_span_associations", "candidate_binding_associations", "ambiguous_scopes")} for m in METHODS},
              "documents": documents, "examples": {k: next((e for e in example_pool if predicate(e)), None) for k, predicate in selectors.items()},
              "complexity": complexity(), "compilation_tools": {k: shutil.which(k) for k in ("pdflatex", "lualatex", "xelatex", "latexmk", "tectonic", "kpsewhich", "rustex")},
              "preservation": {"existing_files_checked": len(preserved), "all_unchanged": True}}
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
