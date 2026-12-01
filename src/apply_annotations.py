"""Validate accepted decisions and safely apply them to output copies."""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from expression_document import parse_papers, find_ast_occurrences
from review_workflow import find_generic_candidates, find_expression_candidates
from smglom_notation_extractor import scan_available_smglom
from collections import defaultdict
from dataclasses import dataclass, field

# Report stored review decisions that no longer match the current scanner.


PAPERS_DIR = Path(__file__).resolve().parents[1] / "papers"


PROJECT_DIR = Path(__file__).resolve().parents[1]
DECISION_FILE = PROJECT_DIR / "decisions" / "review_results.json"


def _normalise_file(path):
    return str(path).replace("\\", "/")


def decision_occurrence_key(decision):
    return (_normalise_file(decision.get("file", "")), decision.get("start"), decision.get("end"))


def match_occurrence_key(match, papers_dir):
    base = Path(papers_dir)
    relative = match["file"].name if base.is_file() else match["file"].relative_to(base)
    return (_normalise_file(relative), match["source_start"], match["source_end"])


def _select_candidate(decision, candidates):
    matching = [
        candidate for candidate in candidates
        if candidate.get("macro") == decision.get("semantic_macro")
    ]
    repository = decision.get("semantic_repository")
    module = decision.get("semantic_module")
    if repository:
        matching = [item for item in matching if item.get("repository") == repository]
    if module:
        matching = [item for item in matching if item.get("module") == module]
    if len(matching) == 1:
        return matching[0]
    if len({(c.get("repository"), c.get("module"), c.get("macro")) for c in matching}) != 1:
        return None
    stored = decision.get("candidate_classification")
    if stored and matching:
        keys = ("pattern_type", "grammar_adapter", "implicit", "separator", "operator",
                "command", "node_kind", "argument_roles")
        matching = [item for item in matching if all(
            item.get("classification", {}).get(key) == stored.get(key) for key in keys)]
        # Multiple catalogue records with the same semantic identity and the
        # same structural interpretation are presentation provenance variants,
        # not distinct reviewer choices.
        if matching:
            signatures = {json.dumps({key: item["classification"].get(key) for key in keys},
                                     sort_keys=True) for item in matching}
            if len(signatures) == 1:
                return matching[0]
    return None


def validate_decisions(decisions, records=None, papers_dir=PAPERS_DIR):
    """Partition decisions without changing the stored decision file."""
    if records is None:
        records = scan_available_smglom()
    candidates_by_symbol = {}
    occurrences_by_candidate = {}
    regex_cache = {}
    current_sources = {}
    valid = []
    valid_matches = []
    stale = []
    unverifiable = []
    from notation_catalog import build_expression_config
    default_config = build_expression_config(records=records)

    for index, decision in enumerate(decisions):
        if decision.get("annotation_ready") is False or decision.get("decision") == "unresolved":
            unverifiable.append((index, decision, "meaning unresolved; no executable semantic definition"))
            continue
        symbol = decision.get("visible_symbol")
        macro = decision.get("semantic_macro")
        if symbol is None or not macro:
            unverifiable.append((index, decision, "missing notation metadata"))
            continue

        method = decision.get("method", "ast")
        if (method not in {"ast", "regex", "hybrid"}
                or ("regex_pattern_id" in decision and method == "ast")
                or ("matching_profile" in decision and method != "hybrid")):
            unverifiable.append((index, decision, "unknown annotation method"))
            continue
        if method in {"regex", "hybrid"}:
            from notation_catalog import REGEX_PROFILE, build_catalog, compile_regex_catalog
            from expression_document import find_regex_review_matches, HYBRID_PROFILE
            if (decision.get("compiler_profile") != REGEX_PROFILE
                    or (method == "hybrid" and decision.get("matching_profile") != HYBRID_PROFILE)):
                unverifiable.append((index, decision, f"{method} compiler or matcher profile mismatch"))
                continue
            if (decision.get("decision") != "accepted" or not decision.get("semantic_suggestion")
                    or (method == "hybrid" and decision.get("annotation_ready") is not True)):
                unverifiable.append((index, decision, f"{method} decision is not an accepted replacement"))
                continue
            config_key = (method, json.dumps(decision.get("expression_config"), sort_keys=True))
            if config_key not in regex_cache:
                patterns = compile_regex_catalog(build_catalog(records))
                by_span = defaultdict(list)
                for match in find_regex_review_matches(papers_dir, patterns, method=method):
                    by_span[match_occurrence_key(match, Path(papers_dir))].append(match)
                regex_cache[config_key] = ({p["pattern_id"]: p for p in patterns}, by_span)
            patterns_by_id, by_span = regex_cache[config_key]
            pattern = patterns_by_id.get(decision.get("regex_pattern_id"))
            if pattern is None or pattern["status"] != "annotation-capable" or not pattern["specificity"]["literal_tokens"]:
                unverifiable.append((index, decision, f"{method} pattern is missing or not annotation-capable"))
                continue
            entry = pattern["entry"]
            if any(entry.get(key) != decision.get(stored) for key, stored in (
                    ("macro", "semantic_macro"), ("module", "semantic_module"),
                    ("repository", "semantic_repository"))):
                unverifiable.append((index, decision, f"{method} semantic identity mismatch"))
                continue
            matched, candidate = None, None
            for match in by_span.get(decision_occurrence_key(decision), []):
                candidate = next((c for c in match["regex_candidates"]
                                  if c["regex_pattern_id"] == decision["regex_pattern_id"]), None)
                if candidate is not None:
                    matched = match
                    break
        else:
            direct_classification = decision.get("candidate_classification")
            search_key = (symbol, json.dumps(decision.get("expression_config"), sort_keys=True),
                          bool(direct_classification))
            if search_key not in candidates_by_symbol:
                if direct_classification:
                    from notation_catalog import annotation_candidates, build_catalog
                    candidates_by_symbol[search_key] = annotation_candidates(build_catalog(records))
                else:
                    candidates_by_symbol[search_key] = find_generic_candidates(symbol, records)
            candidate = _select_candidate(decision, candidates_by_symbol[search_key])
            if candidate is None:
                unverifiable.append((index, decision, "semantic candidate not found uniquely"))
                continue

            candidate_key = (
                candidate.get("repository"), candidate.get("module"),
                candidate.get("macro"), symbol,
                json.dumps(decision.get("expression_config"), sort_keys=True),
            )
            classification = dict(candidate["classification"])
            if "expression_config" in decision:
                classification["expression_config"] = decision["expression_config"]
            if candidate_key not in occurrences_by_candidate:
                from notation_catalog import build_expression_config
                expression_config = build_expression_config(
                    None, records)
                regions = parse_papers(papers_dir, expression_config)
                for region in regions:
                    base = Path(papers_dir)
                    relative = region.file.name if base.is_file() else region.file.relative_to(base)
                    current_sources[_normalise_file(relative)] = region.source
                matches = find_ast_occurrences(
                    regions, classification,
                    expression_config, candidate)
                occurrences_by_candidate[candidate_key] = {
                    match_occurrence_key(match, Path(papers_dir)): match
                    for match in matches
                }

            matched = occurrences_by_candidate[candidate_key].get(decision_occurrence_key(decision))
        item = (index, decision)
        source_matches = matched is not None and decision.get("source_hash") == hashlib.sha256(
            matched["source_expression"].encode("utf-8")).hexdigest()
        if source_matches:
            if method in {"regex", "hybrid"} and (
                    decision.get("arguments") != matched["arguments"]
                    or decision.get("argument_slots") != matched["argument_slots"]
                    or tuple(map(tuple, decision.get("argument_spans", []))) != tuple(matched["argument_spans"])
                    or decision.get("matched_expression") != matched["source_expression"]):
                unverifiable.append((index, decision, f"{method} argument captures do not match the source"))
                continue
            if "semantic_suggestion" in decision:
                from review_workflow import generate_classified_suggestion
                expected = generate_classified_suggestion(matched, candidate)
                if expected is None or decision["semantic_suggestion"] != expected:
                    unverifiable.append((index, decision, "replacement does not match validated semantic arguments"))
                    continue
            valid.append(item)
            matched["validated_identity"] = {
                "semantic_repository": candidate.get("repository") if method == "ast" else entry.get("repository"),
                "semantic_module": candidate.get("module") if method == "ast" else entry.get("module"),
            }
            valid_matches.append((index, decision, matched))
        else:
            source = current_sources.get(_normalise_file(decision.get("file", "")))
            start, end = decision.get("start"), decision.get("end")
            if (source is not None and type(start) is int and type(end) is int
                    and 0 <= start < end <= len(source) and decision.get("source_hash") ==
                    hashlib.sha256(source[start:end].encode("utf-8")).hexdigest()):
                unverifiable.append((index, decision, "source unchanged; current catalogue grammar cannot establish this scope"))
            else:
                stale.append(item)

    return {"valid": valid, "valid_matches": valid_matches,
            "stale": stale, "unverifiable": unverifiable}


def materialize_valid_decisions(validation):
    """Return independently usable copies of the validated current decisions."""
    current = [dict(decision, **(match or {}).get("validated_identity", {})) for _, decision, match in validation.get("valid_matches", [])
               if decision.get("decision") == "accepted" and decision.get("semantic_suggestion")]
    if len({decision.get("method", "ast") for decision in current}) > 1:
        raise ValueError("Apply different matching methods in separate batches and output copies")
    return current


def remove_stale_decisions(decisions, stale_indexes, decision_file, confirmation):
    """Remove reported entries only after exact confirmation and make a backup."""
    if confirmation != "REMOVE":
        return False
    decision_file = Path(decision_file)
    backup = decision_file.with_suffix(decision_file.suffix + ".bak")
    shutil.copy2(decision_file, backup)
    stale_indexes = set(stale_indexes)
    retained = [item for index, item in enumerate(decisions) if index not in stale_indexes]
    temporary = decision_file.with_suffix(decision_file.suffix + ".tmp")
    temporary.write_text(
        json.dumps(retained, indent=4, ensure_ascii=False), encoding="utf-8"
    )
    temporary.replace(decision_file)
    return True


def _describe(decision):
    return (
        f"{decision.get('decision', 'unknown'):8} "
        f"{decision.get('semantic_macro', '?'):12} "
        f"{decision.get('file', '?')}:{decision.get('line', '?')}:"
        f"{decision.get('column', '?')}  {decision.get('matched_expression', '')!r}"
    )


def validate_main():
    parser = argparse.ArgumentParser(
        description="Dry-run validation of stored notation review decisions."
    )
    parser.add_argument(
        "--symbol", help="Only report one visible notation; use --symbol=- for minus."
    )
    parser.add_argument(
        "--remove-stale", action="store_true",
        help="Offer to remove reported stale entries after explicit confirmation.",
    )
    arguments = parser.parse_args()

    if not DECISION_FILE.exists():
        print(f"Decision file does not exist: {DECISION_FILE}")
        return
    decisions = json.loads(DECISION_FILE.read_text(encoding="utf-8"))
    selected = [
        (index, decision) for index, decision in enumerate(decisions)
        if arguments.symbol is None or decision.get("visible_symbol") == arguments.symbol
    ]
    selected_decisions = [decision for _, decision in selected]
    report = validate_decisions(selected_decisions)

    print(f"Checked: {len(selected_decisions)}")
    print(f"Current: {len(report['valid'])}")
    print(f"Stale: {len(report['stale'])}")
    print(f"Unverifiable: {len(report['unverifiable'])}")
    if report["stale"]:
        print("\nStale decisions:")
        for _, decision in report["stale"]:
            print(
                _describe(decision)
                + "  reason=current scanner no longer returns this occurrence"
            )

    if not arguments.remove_stale or not report["stale"]:
        print("\nDry run only. No decisions were changed.")
        return

    original_indexes = [selected[index][0] for index, _ in report["stale"]]
    confirmation = input(
        f"Type REMOVE to delete {len(original_indexes)} stale decision(s) "
        "after creating a .bak file: "
    ).strip()
    if remove_stale_decisions(decisions, original_indexes, DECISION_FILE, confirmation):
        print(f"Removed {len(original_indexes)} stale decision(s).")
        print(f"Backup: {DECISION_FILE.with_suffix(DECISION_FILE.suffix + '.bak')}")
    else:
        print("No decisions were changed.")


# Plan and apply reviewed semantic annotations against immutable source spans.


OUTPUT_DIR = PROJECT_DIR / "output" / "annotated_papers"


@dataclass
class PlannedReplacement:
    start: int
    end: int
    original: str
    replacement: str
    decision: dict
    decision_id: str
    children: list = field(default_factory=list)
    parent: object = None

    @property
    def macro(self):
        return self.decision.get("semantic_macro", "")


def build_module_declaration(module_name, repository):
    if not repository or not module_name:
        raise ValueError("Explicit catalogue repository and module provenance is required")
    return f"\\usemodule[smglom/{repository}]{{mod?{module_name}}}"


def load_accepted_decisions(decision_file=None):
    path = Path(decision_file) if decision_file is not None else DECISION_FILE
    if not path.exists():
        print("Decision file does not exist.")
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [item for item in data
            if item.get("decision") == "accepted" and item.get("semantic_suggestion")]


def prepare_output_folder(papers_dir=None, output_dir=None):
    source = Path(papers_dir) if papers_dir is not None else PAPERS_DIR
    output = Path(output_dir) if output_dir is not None else OUTPUT_DIR
    source, output = source.resolve(), output.resolve()
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("Annotated output must be separate from original papers")
    if output.exists():
        shutil.rmtree(output)
    if source.is_file():
        output.mkdir(parents=True)
        shutil.copy2(source, output / source.name)
    else:
        shutil.copytree(source, output)


def insert_required_modules(text, module_names):
    specs = set(module_names)
    if any(not isinstance(item, tuple) or len(item) != 2 or not all(item) for item in specs):
        raise ValueError("Module imports require explicit (repository, module) provenance")
    declarations = [build_module_declaration(module, repository)
                    for repository, module in sorted(specs)
                    if build_module_declaration(module, repository) not in text]
    if not declarations:
        return text
    insertion = "\n".join(declarations) + "\n"
    first_line = text.find("\n")
    return insertion + text if first_line == -1 else text[:first_line + 1] + insertion + text[first_line + 1:]


def _decision_span(decision, source):
    start, end = decision.get("start"), decision.get("end")
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(source):
        return None
    original = source[start:end]
    if hashlib.sha256(original.encode("utf-8")).hexdigest() != decision.get("source_hash"):
        return None
    return start, end, original


def _decision_id(decision, index):
    return decision.get("decision_id") or (
        f"{decision.get('file', '?')}:{decision.get('line', '?')}:"
        f"{decision.get('column', '?')}:{decision.get('semantic_macro', '?')}:{index}")


def _relationship(left, right):
    if left.start == right.start and left.end == right.end:
        return "same_span"
    if left.end <= right.start or right.end <= left.start:
        return "disjoint"
    if left.start <= right.start and right.end <= left.end:
        return "contains"
    if right.start <= left.start and left.end <= right.end:
        return "nested_in"
    return "partial_overlap"


def build_application_plan(source, decisions, relative_file=""):
    """Build a deterministic replacement forest without changing *source*."""
    stale, candidates = [], []
    for index, decision in enumerate(decisions):
        span = _decision_span(decision, source)
        if span is None:
            stale.append({"decision": decision, "reason": "source_span_mismatch"})
            continue
        start, end, original = span
        candidates.append(PlannedReplacement(
            start, end, original, decision["semantic_suggestion"], decision,
            _decision_id(decision, index)))

    unique = {}
    for item in candidates:
        unique.setdefault((item.start, item.end, item.macro, item.replacement), item)
    candidates = sorted(unique.values(), key=lambda item: (item.start, -item.end, item.macro, item.decision_id))

    same_span_conflicts, partial_conflicts, conflicted = [], [], set()
    by_span = defaultdict(list)
    for item in candidates:
        by_span[(item.start, item.end)].append(item)
    for span, items in by_span.items():
        if len({(item.macro, item.replacement) for item in items}) > 1:
            same_span_conflicts.append({"file": relative_file, "start": span[0], "end": span[1],
                "source_expression": source[span[0]:span[1]], "decisions": items,
                "relationship": "same_span"})
            conflicted.update(id(item) for item in items)
    for position, left in enumerate(candidates):
        for right in candidates[position + 1:]:
            if right.start >= left.end:
                break
            if _relationship(left, right) == "partial_overlap":
                partial_conflicts.append({"file": relative_file,
                    "start": max(left.start, right.start), "end": min(left.end, right.end),
                    "source_expression": source[max(left.start, right.start):min(left.end, right.end)],
                    "decisions": [left, right], "relationship": "partial_overlap"})
                conflicted.update((id(left), id(right)))

    safe = [item for item in candidates if id(item) not in conflicted]
    nested_relationships = 0
    for child in safe:
        containers = [parent for parent in safe if parent is not child
                      and parent.start <= child.start and child.end <= parent.end
                      and (parent.start, parent.end) != (child.start, child.end)]
        if containers:
            parent = min(containers, key=lambda item: (item.end - item.start, item.start))
            child.parent = parent
            parent.children.append(child)
            nested_relationships += 1
    for item in safe:
        item.children.sort(key=lambda child: (child.start, child.end))
    roots = [item for item in safe if item.parent is None]
    return {"roots": roots, "safe": safe, "stale": stale,
            "same_span_conflicts": same_span_conflicts,
            "partial_overlap_conflicts": partial_conflicts,
            "nested_relationships": nested_relationships,
            "independent_replacements": sum(not item.children for item in roots),
            "unique_source_nodes": len(by_span),
            "nodes_with_one_semantic_decision": sum(
                len({(x.macro, x.replacement) for x in values}) == 1 for values in by_span.values()),
            "nodes_with_competing_semantic_decisions": len(same_span_conflicts)}


def _render_node(node):
    rendered = node.replacement
    for child in node.children:
        position = rendered.find(child.original)
        source_position = node.original.find(child.original)
        if position == -1 or source_position == -1:
            raise ValueError(f"child source is absent from parent template: {child.original!r}")
        if (node.original.find(child.original, source_position + 1) != -1
                or rendered.find(child.original, position + 1) != -1):
            raise ValueError(f"child source is ambiguous in parent template: {child.original!r}")
        child_rendered = _render_node(child)
        if re.search(r"\\[A-Za-z]+$", child_rendered) and re.match(r"[A-Za-z]", rendered[position + len(child.original):]):
            child_rendered += "{}"
        rendered = rendered[:position] + child_rendered + rendered[position + len(child.original):]
    return rendered


def render_application_plan(source, plan):
    def count(node):
        return 1 + sum(count(child) for child in node.children)

    rendered, failed = [], []
    for root in plan["roots"]:
        try:
            rendered.append((root.start, root.end, _render_node(root), root))
        except ValueError as error:
            failed.append({"decision": root.decision, "reason": "nested_render_failure",
                           "detail": str(error), "decision_count": count(root)})
    result = source
    for start, end, replacement, _ in sorted(rendered, key=lambda item: item[0], reverse=True):
        if re.search(r"\\[A-Za-z]+$", replacement) and re.match(r"[A-Za-z]", result[end:]):
            replacement += "{}"
        result = result[:start] + replacement + result[end:]
    rendered_count = sum(count(root) for _, _, _, root in rendered)
    return result, rendered, failed, rendered_count


def apply_annotations(decisions, return_report=False, output_dir=None):
    """Apply an already validated set of decisions to copied documents."""
    output_dir = Path(output_dir) if output_dir is not None else OUTPUT_DIR
    grouped = defaultdict(list)
    for decision in decisions:
        grouped[decision["file"]].append(decision)
    report = {"eligible_current_decisions": len(decisions), "unique_source_nodes": 0,
              "same_span_conflicts": 0, "partial_overlap_conflicts": 0,
              "nested_relationships": 0, "nested_compositions": 0,
              "independent_replacements": 0, "successfully_rendered_decisions": 0,
              "successfully_written_files": 0, "failed_decisions": 0,
              "failure_reasons": defaultdict(int), "modules_inserted": [], "files": []}
    inserted = set()
    for relative_file in sorted(grouped):
        output_file = output_dir / Path(relative_file)
        if not output_file.exists():
            count = len(grouped[relative_file])
            report["failed_decisions"] += count
            report["failure_reasons"]["file_not_found"] += count
            continue
        source = output_file.read_bytes().decode("utf-8")
        plan = build_application_plan(source, grouped[relative_file], relative_file)
        transformed, roots, render_failures, rendered_count = render_application_plan(source, plan)
        successful = []
        def visit(node):
            successful.append(node)
            for child in node.children:
                visit(child)
        for _, _, _, root in roots:
            visit(root)
        modules = {(item.decision.get("semantic_repository"),
                    item.decision.get("semantic_module")) for item in successful
                   if item.decision.get("semantic_module")}
        final = insert_required_modules(transformed, modules)
        if final != source:
            output_file.write_bytes(final.encode("utf-8"))
        report["successfully_written_files"] += 1
        report["unique_source_nodes"] += plan["unique_source_nodes"]
        report["same_span_conflicts"] += len(plan["same_span_conflicts"])
        report["partial_overlap_conflicts"] += len(plan["partial_overlap_conflicts"])
        report["nested_relationships"] += plan["nested_relationships"]
        report["nested_compositions"] += sum(bool(item.children) for item in successful)
        report["independent_replacements"] += plan["independent_replacements"]
        report["successfully_rendered_decisions"] += rendered_count
        same_failed = sum(len(item["decisions"]) for item in plan["same_span_conflicts"])
        overlap_failed = len({id(x) for item in plan["partial_overlap_conflicts"] for x in item["decisions"]})
        failures = {"source_span_mismatch": len(plan["stale"]),
                    "semantic_conflict_same_span": same_failed,
                    "overlapping_replacement_conflict": overlap_failed,
                    "nested_render_failure": sum(item["decision_count"] for item in render_failures)}
        for reason, count in failures.items():
            report["failure_reasons"][reason] += count
            report["failed_decisions"] += count
        inserted.update(modules)
        report["files"].append({"file": relative_file, "plan": plan,
                                "render_failures": render_failures})
    report["modules_inserted"] = sorted(
        [{"repository": repo, "module": module} for repo, module in inserted],
        key=lambda item: (item["repository"], item["module"]))
    report["failure_reasons"] = {key: value for key, value in report["failure_reasons"].items() if value}
    return report if return_report else report["successfully_rendered_decisions"]


def _group(decisions):
    grouped = defaultdict(list)
    for decision in decisions:
        grouped[decision["file"]].append(decision)
    return grouped


def _print_conflict(item):
    print(f"  {item['file']} [{item['start']}:{item['end']}] {item['source_expression']!r}")
    print(f"    relationship: {item['relationship']}")
    for decision in item["decisions"]:
        print(f"    {decision.decision_id}: \\{decision.macro}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-conflicts", action="store_true",
                        help="Validate and report the immutable-source plan without writing output")
    parser.add_argument("--decisions", type=Path, help="Use an isolated decision file")
    parser.add_argument("--papers", type=Path, help="Original TeX file or directory")
    parser.add_argument("--output", type=Path, help="Destination for annotated copies")
    args = parser.parse_args(argv)
    papers = args.papers if args.papers is not None else PAPERS_DIR
    output = args.output if args.output is not None else OUTPUT_DIR
    accepted = load_accepted_decisions(args.decisions)
    if not accepted:
        print("No accepted annotations were found.")
        return 0
    if args.output is None and len({item.get("method") for item in accepted}) == 1 and accepted[0].get("method") in {"regex", "hybrid"}:
        output = OUTPUT_DIR.with_name(accepted[0]["method"] + "_" + OUTPUT_DIR.name)
    validation = validate_decisions(accepted, papers_dir=papers)
    current = materialize_valid_decisions(validation)
    print(f"Accepted total: {len(accepted)}")
    print(f"Validated current: {len(current)}")
    print(f"Stale: {len(validation['stale'])}")
    print(f"Unverifiable: {len(validation['unverifiable'])}")
    print(f"Eligible for application: {len(current)}")
    if args.check_conflicts:
        for relative_file, file_decisions in sorted(_group(current).items()):
            path = papers if papers.is_file() else papers / relative_file
            source = path.read_bytes().decode("utf-8")
            plan = build_application_plan(source, file_decisions, relative_file)
            print(f"\n{relative_file}: unique nodes={plan['unique_source_nodes']}, "
                  f"nested={plan['nested_relationships']}, safe={len(plan['safe'])}")
            for item in plan["same_span_conflicts"] + plan["partial_overlap_conflicts"]:
                _print_conflict(item)
        return 0
    prepare_output_folder(papers, output)
    report = apply_annotations(current, return_report=True, output_dir=output)
    print(json.dumps({key: value for key, value in report.items() if key != "files"}, indent=2))
    print(f"Annotated documents: {output}")
    print("Original documents were not modified.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
