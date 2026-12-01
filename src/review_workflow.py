import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from parser_diagnostics import format_region_failure

from smglom_notation_extractor import scan_available_smglom


PROJECT_DIR = Path(__file__).resolve().parents[1]
PAPERS_DIR = PROJECT_DIR / "papers"

DECISIONS_DIR = PROJECT_DIR / "decisions"

DECISION_FILE = (
    DECISIONS_DIR
    / "review_results.json"
)




def find_generic_candidates(symbol, records=None):
    """Search all loaded notation data by spelling, macro, meaning or module."""
    from notation_catalog import build_catalog, search_catalog, annotation_candidates
    if records is None:
        records = scan_available_smglom(quiet=True)
    return annotation_candidates(search_catalog(build_catalog(records), symbol))


def find_expression_candidates(symbol, configuration, records=None):
    """Search catalogue and user definitions, including configured variants."""
    from notation_catalog import build_catalog, search_catalog, annotation_candidates
    from expression_parser import NotationRegistry
    if records is None:
        records = scan_available_smglom(quiet=True)
    registry = NotationRegistry.from_config(configuration)
    spellings = {symbol}
    for fixity in ("infix", "prefix", "postfix"):
        op = registry.operators.get((symbol, fixity))
        if op:
            spellings.add(op.token)
    catalogue = build_catalog(records, configuration)
    candidates = []
    for spelling in sorted(spellings):
        for candidate in annotation_candidates(search_catalog(catalogue, spelling)):
            # Imported operators in a compiled config must not duplicate the
            # actual SMGloM candidate and lose its module provenance.
            if candidate.get("record") is None and any(item["macro"] == candidate["macro"] for item in candidates):
                continue
            if candidate not in candidates:
                candidates.append(candidate)
    return candidates


def structural_review_classification(symbol, configuration):
    """Return display-only structural metadata for explicitly reviewable syntax.

    The opt-in ``review_labels`` entry is deliberately separate from semantic
    mappings.  It lets the UI explain a parsed scope when its real semantic
    catalogue is unavailable, without producing an annotation candidate.
    """
    from expression_parser import NotationRegistry
    if symbol not in configuration.get("review_labels", {}):
        return None
    registry = NotationRegistry.from_config(configuration)
    operator = registry.operators.get((symbol, "infix"))
    if operator is None:
        return None
    pattern = "sequence" if operator.arity == "variable" else "binary_infix"
    rule = {
        "pattern_type": pattern,
        "separator" if pattern == "sequence" else "operator": operator.token,
        "argument_count": 2,
        "structural_name": configuration["review_labels"][symbol],
    }
    labels = configuration.get("review_argument_labels", {}).get(symbol)
    if labels:
        rule["review_argument_labels"] = dict(labels)
    status = configuration.get("review_unavailable_status", {}).get(symbol)
    if status:
        rule["semantic_unavailable_status"] = status
    return rule


def run_structural_preview(symbol, papers_dir=PAPERS_DIR, expression_config=None,
                           parsed_regions=None, show_ast=False, scope_order="innermost",
                           semantic_status=None, compact=False, decision_file=None):
    """Render parsed scopes with no semantic candidate and never write decisions."""
    return run_structural_review(symbol, papers_dir, expression_config, parsed_regions,
                                 show_ast, scope_order, semantic_status, preview=True, compact=compact, decision_file=decision_file)


def run_structural_review(symbol, papers_dir=PAPERS_DIR, expression_config=None,
                          parsed_regions=None, show_ast=False, scope_order="innermost",
                          semantic_status=None, preview=False, compact=False, decision_file=None):
    """Review parsed scopes without claiming an executable semantic definition."""
    if expression_config is None:
        from notation_catalog import build_expression_config
        expression_config = build_expression_config()
    from notation_catalog import build_expression_config
    from expression_document import find_structural_occurrences, parse_papers
    expression_config = build_expression_config(expression_config)
    regions = parsed_regions if parsed_regions is not None else parse_papers(
        papers_dir, expression_config)
    if not preview and not compact:
        for region in regions:
            if region.error:
                print(format_region_failure(region))
    matches = find_structural_occurrences(
        regions, symbol, expression_config, semantic_status)
    from notation_catalog import REGEX_LEXEME
    if len(REGEX_LEXEME.findall(symbol)) > 1:
        matches = [m for m in matches if m["source_expression"] == symbol]
    from review_scope import build_review_scopes, render_review_scope, render_review_summary
    scopes = build_review_scopes(matches, (), scope_order, include_structural=True)
    if not scopes:
        if not preview:
            print("No structurally parsed occurrences match this query; no meaning was recorded.")
        return 0
    print(f"Found {len(scopes)} structural review scope(s) in the paper collection.")
    if compact:
        print(render_review_summary(scopes, "ast", papers_dir, symbol, preview))
    decisions = []
    for number, scope in enumerate(scopes, 1):
        print(render_review_scope(scope, number, len(scopes), show_ast, compact=compact))
        if not preview:
            action = choose_candidate([])
            if action is None:
                break
            decisions.append(build_unresolved_decision(
                scope.match, symbol, papers_dir, expression_config, action))
    if preview:
        print("\nPreview mode: no decisions were written.")
        return len(scopes)
    total = ((save_decisions(decisions, decision_file) if decision_file is not None else save_decisions(decisions))
             if decisions else len(load_existing_decisions(decision_file)))
    print(f"Saved {len(decisions)} unresolved decision(s). Total stored: {total}")
    if decisions:
        print("Meanings remain unresolved until an annotation-ready semantic definition is configured and accepted.")
    return len(decisions)


def build_unresolved_decision(match, symbol, papers_dir, configuration, action):
    """Persist human intent separately from executable semantic annotations."""
    if action not in {"meaning", "unresolved"}:
        raise ValueError("Expected a meaning or unresolved review action")
    meaning = ""
    if action == "meaning":
        while not meaning:
            meaning = input("Describe the intended meaning (stored for review, not applied): ").strip()
    source = match["source_expression"]
    base, path = Path(papers_dir), Path(match["file"])
    relative = path.name if base.is_file() else str(path.relative_to(base))
    record = {
        "visible_symbol": symbol, "file": relative,
        "line": match["line"], "column": match["column"],
        "start": match["source_start"], "end": match["source_end"],
        "matched_expression": source, "full_text": match["text"],
        "source_hash": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "decision": "unresolved", "semantic_meaning": meaning or None,
        "semantic_status": "user_provided_meaning" if meaning else "unresolved",
        "semantic_macro": None, "semantic_suggestion": None,
        "annotation_ready": False,
        "configuration_source": "human review",
        "meaning_provenance": {
            "source": "human review", "method": "interactive input",
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        },
        "pattern_type": match["pattern_type"],
        "expression_config": configuration,
    }
    identity = "\0".join((relative, str(record["start"]), str(record["end"]), symbol, source))
    record["decision_id"] = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    if match.get("method") in {"regex", "hybrid"}:
        record.update(method=match["method"], compiler_profile=match["compiler_profile"],
                      regex_pattern_id=match["patterns"][0]["pattern_id"],
                      argument_spans=match["argument_spans"], argument_slots=match["argument_slots"])
        if match["method"] == "hybrid":
            record["matching_profile"] = match["matching_profile"]
        record["decision_id"] = hashlib.sha256((match["method"] + "\0" + record["regex_pattern_id"]
                                               + "\0" + record["decision_id"]).encode()).hexdigest()
    return record

def generate_classified_suggestion(match, candidate):
    """Build a semantic macro call from a classified notation match."""
    pattern_type = candidate["classification"].get("pattern_type")
    arguments = match.get("arguments", [])
    if match.get("pattern_type") != pattern_type:
        return None

    if candidate["classification"].get("grammar_adapter"):
        from notation_catalog import adapter_suggestion
        if match.get("method") in {"regex", "hybrid"} and candidate.get("args") == "a":
            arguments = match["argument_surfaces"]
        return adapter_suggestion(candidate["macro"], arguments,
                                  pattern_type == "sequence" or candidate.get("args") == "a")

    if not arguments:
        return None

    macro = "\\" + candidate["macro"]
    if pattern_type == "sequence":
        if candidate.get("args") != "a" or len(arguments) < 2:
            return None
        return macro + "{" + ",".join(arguments) + "}"

    if pattern_type in {"command", "binary_infix", "unary", "bound_construct"}:
        expected = candidate["classification"].get("argument_count")
        if expected != len(arguments):
            return None
        return macro + "".join("{" + argument + "}" for argument in arguments)

    return None


def build_review_decision(match, selected, classification, papers_dir, decision="accepted"):
    """Build the persisted record after an explicit human candidate choice."""
    suggestion = generate_classified_suggestion(match, selected)
    if suggestion is None:
        return None
    macro = selected.get("macro", selected.get("semantic_macro"))
    base = Path(papers_dir)
    match_file = Path(match["file"])
    relative = match_file.name if base.is_file() else str(match_file.relative_to(base))
    record = {
        "visible_symbol": (match.get("matched_visible_notation")
                           if match.get("matched_visible_notation") is not None
                           else classification.get("separator", "")),
        "semantic_macro": macro,
        "semantic_meaning": selected.get("name", macro),
        "semantic_module": selected.get("module"),
        "semantic_repository": selected.get("repository"),
        "pattern_type": match["pattern_type"],
        "argument_count": len(match["arguments"]),
        "arguments": match["arguments"],
        "file": relative,
        "line": match["line"], "column": match["column"],
        "full_text": match["text"],
        "matched_expression": match["matched_expression"],
        "semantic_suggestion": suggestion,
        "decision": decision,
        "argument_roles": list(classification.get("argument_roles", [])),
        "configuration_source": selected.get(
            "semantic_source", selected.get("source", "SMGloM" if selected.get("record") else
                                             "user configuration")),
        "candidate_classification": dict(selected["classification"]),
        "adapter_family": selected["classification"].get("grammar_adapter"),
    }
    if "expression_config" in classification:
        record["expression_config"] = classification["expression_config"]
    record["start"] = match["source_start"]
    record["end"] = match["source_end"]
    record["review_target_selection"] = match.get(
        "review_target_selection", "automatic")
    source_snapshot = match["source_expression"]
    record["source_hash"] = hashlib.sha256(source_snapshot.encode("utf-8")).hexdigest()
    identity = "\0".join((record["file"], str(record["start"]),
                            str(record["end"]), macro, source_snapshot))
    record["decision_id"] = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    if match.get("method") in {"regex", "hybrid"}:
        record.update(method=match["method"], compiler_profile=match["compiler_profile"],
                      regex_pattern_id=selected["regex_pattern_id"], annotation_ready=True,
                      argument_spans=match["argument_spans"], argument_slots=match["argument_slots"])
        if match["method"] == "hybrid":
            record["matching_profile"] = match["matching_profile"]
        record["decision_id"] = hashlib.sha256((match["method"] + "\0" + selected["regex_pattern_id"]
                                               + "\0" + record["decision_id"]).encode()).hexdigest()
    return record


def run_generic_review(symbol, candidates, papers_dir=PAPERS_DIR, expression_config=None,
                       parsed_regions=None, preview=False, show_ast=False,
                       scope_order="innermost", range_selection=None, method="ast", decision_file=None, compact=False):
    """Review classified matches and persist the human's decisions."""
    if method not in {"ast", "regex", "hybrid"}:
        raise ValueError("Review method must be ast, regex or hybrid")
    from expression_document import find_source_expression_spans
    from notation_catalog import REGEX_LEXEME
    catalogue_query = any(
        symbol.lstrip("\\").casefold() == str(c.get("macro") or "").casefold()
        or symbol.casefold() == str(c.get("name") or "").casefold()
        or symbol in (c.get("visible"), c.get("notation"), *c.get("variants", ()),
                      *(c.get("classification", {}).get(k) for k in ("operator", "separator", "command", "token")))
        for c in candidates)
    source_spans = [] if catalogue_query else find_source_expression_spans(papers_dir, symbol)
    query_tokens = REGEX_LEXEME.findall(symbol)
    expression_like = not catalogue_query and len(query_tokens) > 1 and any(not t.isalpha() for t in query_tokens)
    expression_search = bool(source_spans) and len(query_tokens) > 1
    if not source_spans and (expression_like or (not candidates and len(query_tokens) > 1)):
        print("No catalogue match or exact mathematical source occurrence. Expression searches preserve spelling and whitespace.")
        return 0
    if range_selection is None:
        # Preserve the programmatic API while enabling correction in the
        # actual interactive CLI. Preview selection remains explicitly opt-in.
        range_selection = (__name__ == "__main__"
                           and (not preview or "--select-range" in sys.argv[1:]))
    if method in {"regex", "hybrid"}:
        from notation_catalog import build_catalog, compile_regex_catalog
        from expression_document import find_regex_review_matches
        from expression_annotation import document_context, rank_candidates
        from review_scope import build_review_scopes
        records = scan_available_smglom(quiet=True)
        catalogue = build_catalog(records, expression_config)
        patterns = compile_regex_catalog(catalogue)
        selected_ids = None if expression_search else {p["pattern_id"] for p in compile_regex_catalog(candidates)}
        decision_file = Path(decision_file) if decision_file is not None else DECISION_FILE.with_name(
            method + "_" + DECISION_FILE.name)
        accepted = [item for item in load_existing_decisions(decision_file)
                    if item.get("method") == method and item.get("decision") == "accepted"]
        from apply_annotations import materialize_valid_decisions, validate_decisions
        history = materialize_valid_decisions(validate_decisions(accepted, records, papers_dir))
        matches = find_regex_review_matches(papers_dir, patterns, selected_ids, method=method)
        if expression_search:
            matches = [m for m in matches if m["source_expression"] == symbol]
        contexts = {}
        for match in matches:
            if match["file"] not in contexts:
                contexts[match["file"]] = document_context(match["document_source"], catalogue)
            match["regex_candidates"] = rank_candidates(
                match["regex_candidates"], {"visible_symbol": match["source_expression"],
                                            "file": match["file"].name},
                contexts[match["file"]], history)
        scopes = build_review_scopes(matches, (), include_structural=True)
        range_selection = False
        if not scopes:
            print(f"Exact source occurs at {len(source_spans)} mathematical location(s), but {method.upper()} has no reviewable match for that exact scope. Matching limits or semantic-markup protection may apply; no fallback was used."
                  if source_spans else f"No anchored {method} review scopes were found. No exact source expression was found either; expression searches preserve spelling and whitespace.")
            return 0
    else:
        # Parse complete regions before offering any semantic choice.
        if expression_config is None:
            from notation_catalog import build_expression_config
            expression_config = build_expression_config()
        from notation_catalog import build_expression_config
        from expression_document import parse_papers
        expression_config = build_expression_config(expression_config)
        if parsed_regions is None:
            parsed_regions = parse_papers(papers_dir, expression_config)
            for region in parsed_regions:
                if region.error and not compact:
                    print(format_region_failure(region))
        from expression_annotation import document_context, rank_candidates
        paths = [Path(papers_dir)] if Path(papers_dir).is_file() else sorted(Path(papers_dir).rglob("*.tex"))
        source = "\n".join(path.read_bytes().decode("utf-8", errors="replace") for path in paths)
        records = scan_available_smglom(quiet=True)
        from notation_catalog import build_catalog, annotation_candidates
        catalogue = build_catalog(records, expression_config)
        context = document_context(source, catalogue)
        history = []
        occurrence = {"visible_symbol": symbol}
        if Path(papers_dir).is_file():
            occurrence["file"] = Path(papers_dir).name
            from apply_annotations import materialize_valid_decisions, validate_decisions
            accepted = [item for item in load_existing_decisions(decision_file) if item.get("decision") == "accepted"]
            history = materialize_valid_decisions(validate_decisions(accepted, records, papers_dir))
        if expression_search:
            candidates = annotation_candidates(catalogue)
        if not candidates:
            print("No semantic candidates were found.")
            return run_structural_review(
                symbol, papers_dir, expression_config, parsed_regions, show_ast,
                scope_order, preview=preview, compact=compact, decision_file=decision_file)
        from expression_document import find_ast_occurrences
        grouped = {}
        for candidate in candidates:
            classification = dict(candidate["classification"], expression_config=expression_config)
            for match in find_ast_occurrences(parsed_regions, classification, expression_config, candidate):
                if expression_search and match["source_expression"] != symbol:
                    continue
                key = (str(match["file"]), match["source_start"], match["source_end"], match["pattern_type"],
                       match.get("adapter_family"), tuple(match["arguments"]), tuple(match.get("argument_roles", ())))
                if key not in grouped:
                    match["classification"] = dict(classification)
                    match["scope_candidates"] = []
                    grouped[key] = match
                grouped[key]["scope_candidates"].append(candidate)
        matches = list(grouped.values())
        for match in matches:
            match["scope_candidates"] = rank_candidates(match["scope_candidates"], occurrence, context, history)
        if not matches:
            print(f"Exact source occurs at {len(source_spans)} mathematical location(s), but AST has no executable semantic match for that exact scope."
                  if expression_search else "No matching occurrences were found in the papers.")
            return run_structural_review(
                symbol, papers_dir, expression_config, parsed_regions, show_ast,
                scope_order, "Catalogue candidates do not match this parsed structure.", preview, compact=compact, decision_file=decision_file)

        from review_scope import build_review_scopes
        scopes = build_review_scopes(matches, candidates, scope_order)
        if not scopes:
            print("No review-ready occurrences were found in the papers.")
            return run_structural_review(
                symbol, papers_dir, expression_config, parsed_regions, show_ast,
                scope_order, "No annotation-ready candidate matches this scope.", preview, compact=compact, decision_file=decision_file)

    from review_scope import render_review_scope, render_review_summary
    print(render_review_summary(scopes, method, papers_dir, symbol, preview))
    print("Query mode: exact source expression; all matching semantic candidates are retained."
          if expression_search else "Query mode: catalogue search; displayed candidates are query-filtered.")
    decisions = []
    for number, scope in enumerate(scopes, start=1):
        if compact and preview:
            text = scope.matched_source.replace("\r", r"\r").replace("\n", r"\n")
            text = text if len(text) <= 120 else text[:117] + "..."
            location = f"{scope.line}:{scope.column}" if Path(papers_dir).is_file() else f"{scope.file.name}:{scope.line}:{scope.column}"
            details = (f" | Candidates: {len(scope.semantic_candidates)} | Ambiguous: {bool(scope.match.get('ambiguous') or len(scope.semantic_candidates) > 1)}"
                       if expression_search else "")
            print(f"[{number}] {location} | {text}{details}")
            continue
        print(render_review_scope(scope, number, len(scopes), show_ast, compact=compact))
        if range_selection:
            scope, range_action = choose_review_range(
                scope, expression_config, parsed_regions, records,
                ranking_context=context, accepted_history=history)
            if range_action == "quit":
                break
            if range_action == "skip":
                continue
            if range_action == "changed":
                print("\nSelected scope:")
                print(scope.highlighted)
                print(render_review_scope(scope, show_ast=show_ast, compact=compact))
        match = scope.match
        classification = dict(match["classification"])
        if expression_config is not None:
            classification["expression_config"] = expression_config
        if not scope.semantic_candidates and preview:
            continue
        selected = scope.semantic_candidates[0] if preview else choose_candidate(
            list(scope.semantic_candidates))
        if selected is None:
            print("Review stopped without selecting a semantic meaning for this scope.")
            break
        if isinstance(selected, str) and selected in {"meaning", "unresolved"}:
            decisions.append(build_unresolved_decision(
                match, symbol, papers_dir, expression_config, selected))
            continue
        suggestion = generate_classified_suggestion(match, selected)
        if suggestion is None:
            continue
        print(f"\nSelected semantic macro: \\{selected['macro']}")
        print(f"Proposed annotation: {suggestion}")
        if preview:
            continue
        decision = ask_for_decision()
        if decision == "quit":
            break
        decisions.append(build_review_decision(
            match, selected, classification, papers_dir, decision))
        print(f"Status: {decision.capitalize()}")

    if preview:
        print("\nPreview mode: no decisions were written.")
        return len(scopes)
    total = save_decisions(decisions, decision_file) if decision_file is not None else save_decisions(decisions)
    print(f"Saved {len(decisions)} decision(s). Total stored: {total}")
    print(f"Decision file: {decision_file if decision_file is not None else DECISION_FILE}")
    if any(item["decision"] == "accepted" for item in decisions):
        command = "py src/apply_annotations.py"
        if decision_file is not None:
            command += f' --decisions "{decision_file}" --papers "{papers_dir}"'
        print(f"Run '{command}' to create annotated copies.")
    return len(decisions)


def recompute_review_scope(scope, alternative, configuration, parsed_regions, records=None,
                           ranking_context=None, accepted_history=()):
    """Rebuild structure and semantics for the selected exact source range."""
    from review_scope import build_review_scope, match_for_alternative
    from expression_document import find_ast_occurrences
    from expression_annotation import match_candidate
    from expression_parser import NotationRegistry
    structural_match = match_for_alternative(scope, alternative)
    node = alternative['node']
    query = node.notation or node.value or alternative['node'].text
    # Re-evaluate both candidates already loaded for this review session and
    # candidates discoverable for the newly selected head. Exact structural
    # matching below decides which remain valid for the corrected range.
    candidates, seen = [], set()
    for candidate in (*scope.semantic_candidates,
                      *find_expression_candidates(query, configuration, records)):
        identity = (candidate.get("macro", candidate.get("semantic_macro")),
                    candidate.get("module"), candidate.get("repository"),
                    repr(candidate.get("classification", {})))
        if identity not in seen:
            seen.add(identity)
            candidates.append(candidate)
    valid, semantic_match = [], None
    for candidate in candidates:
        matches = find_ast_occurrences(
            parsed_regions, candidate["classification"], configuration, candidate)
        selected = next((item for item in matches
                         if item.get("source_start") == alternative['start']
                         and item.get("source_end") == alternative['end']), None)
        if selected is not None:
            selected.setdefault("classification", dict(candidate["classification"]))
            valid.append(candidate)
            semantic_match = semantic_match or selected
            continue
        local = match_candidate(
            alternative['node'], candidate, NotationRegistry.from_config(configuration))
        exact = next((item for item in local
                      if item.get("start") == 0
                      and item.get("end") == len(alternative['node'].text)), None)
        if exact is not None:
            valid.append(candidate)
            if semantic_match is None:
                structural_match.update(
                    classification=dict(candidate["classification"]),
                    pattern_type=exact["pattern_type"],
                    arguments=list(exact.get("arguments", ())),
                    argument_roles=list(exact.get("argument_roles", ())),
                    matched_visible_notation=exact.get("matched_visible_notation", query),
                    structural_node=False)
                semantic_match = structural_match
    if semantic_match is not None:
        semantic_match["review_target_selection"] = "user_corrected"
        from expression_annotation import rank_candidates
        ranked = rank_candidates(
            valid, {
                "matched_visible_notation": semantic_match.get("matched_visible_notation", query),
                "pattern_type": semantic_match.get("pattern_type"),
                "file": semantic_match.get("file"),
            }, ranking_context, accepted_history)
        return build_review_scope(semantic_match, ranked)
    return build_review_scope(structural_match, ())


def choose_review_range(scope, configuration, parsed_regions, records=None, input_fn=None,
                        ranking_context=None, accepted_history=()):
    """Accept or replace the suggested scope without exposing the raw AST."""
    from review_scope import scope_alternatives
    input_fn = input if input_fn is None else input_fn
    while True:
        choice = input_fn(
            "[A] Accept suggested range  [R] Change range  [S] Skip  [Q] Quit: "
        ).strip().lower()
        if choice == "a":
            return scope, "accepted"
        if choice == "s":
            return scope, "skip"
        if choice == "q":
            return scope, "quit"
        if choice != "r":
            print("Please enter A, R, S, or Q.")
            continue
        alternatives = scope_alternatives(scope, configuration)
        if not alternatives:
            print("No alternative structurally complete ranges are available.")
            continue
        print("\nAlternative ranges:")
        for index, alternative in enumerate(alternatives, 1):
            print(f"[{index}] {alternative['node'].text}")
        selected = input_fn("Select a range number (or A to keep suggested): ").strip()
        if selected.lower() == "a":
            return scope, "accepted"
        if not selected.isdigit() or not 1 <= int(selected) <= len(alternatives):
            print("Please enter a listed range number or A.")
            continue
        alternative = alternatives[int(selected) - 1]
        return recompute_review_scope(
            scope, alternative, configuration, parsed_regions, records,
            ranking_context, accepted_history), "changed"


def ask_for_decision():
    """
    Ask the user what to do with the suggestion.
    """

    while True:

        choice = input(
            "[A] Accept  "
            "[R] Reject  "
            "[S] Skip  "
            "[Q] Quit: "
        ).strip().lower()

        if choice == "a":
            return "accepted"

        if choice == "r":
            return "rejected"

        if choice == "s":
            return "skipped"

        if choice == "q":
            return "quit"

        print(
            "Please enter A, R, S, or Q."
        )


def load_existing_decisions(decision_file=None):
    """Read the current decision list; refuse to overwrite malformed data."""
    path = Path(decision_file) if decision_file is not None else DECISION_FILE
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("The decision file must contain a list")
    return data


def decision_key(decision):
    if decision.get("method") in {"regex", "hybrid"}:
        return (decision["method"], decision.get("matching_profile", decision.get("compiler_profile")), decision.get("regex_pattern_id"),
                decision.get("file"), decision.get("start"), decision.get("end"),
                tuple(map(tuple, decision.get("argument_spans", []))))
    if decision.get("start") is None:
        return (decision.get("decision_id"),)
    return (decision.get("file"), decision.get("start"), decision.get("end"),
            decision.get("visible_symbol"))


def save_decisions(decisions, decision_file=None):
    """Replace rereviewed occurrences, retaining all other decisions."""
    path = Path(decision_file) if decision_file is not None else DECISION_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    merged = {decision_key(item): item for item in load_existing_decisions(decision_file)}
    merged.update({decision_key(item): item for item in decisions})
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(list(merged.values()), indent=2, ensure_ascii=False),
                         encoding="utf-8")
    temporary.replace(path)
    return len(merged)


def main():
    # Windows terminals commonly default to a legacy code page. Preserve
    # direct Unicode mathematical input and output without source rewriting.
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    papers_target = PAPERS_DIR
    method = "ast"
    if "--method" in sys.argv:
        index = sys.argv.index("--method")
        if index + 1 >= len(sys.argv) or sys.argv[index + 1] not in {"ast", "regex", "hybrid"}:
            raise ValueError("--method requires ast, regex or hybrid")
        method = sys.argv[index + 1]
    decision_file = None
    if "--decisions" in sys.argv:
        index = sys.argv.index("--decisions")
        if index + 1 >= len(sys.argv):
            raise ValueError("--decisions requires a file path")
        decision_file = Path(sys.argv[index + 1]).resolve()
    preview = "--preview" in sys.argv
    show_ast = "--show-ast" in sys.argv
    scope_order = "innermost"
    if "--scope-order" in sys.argv:
        index = sys.argv.index("--scope-order")
        if index + 1 >= len(sys.argv) or sys.argv[index + 1] not in {"innermost", "outermost"}:
            raise ValueError("--scope-order requires innermost or outermost")
        scope_order = sys.argv[index + 1]
    paper_option = "--paper" in sys.argv
    if paper_option:
        index = sys.argv.index("--paper")
        if index + 1 >= len(sys.argv):
            raise ValueError("--paper requires a TeX file or directory")
        papers_target = Path(sys.argv[index + 1]).resolve()
        if not papers_target.exists():
            raise ValueError(f"Paper target does not exist: {papers_target}")

    if "--list-notations" in sys.argv or "--search" in sys.argv:
        from notation_catalog import main as catalog_main
        options = ["--list"]
        for flag, target in (("--search", "--search"), ("--expression-config", "--config")):
            if flag in sys.argv:
                index = sys.argv.index(flag)
                if index + 1 >= len(sys.argv):
                    raise ValueError(flag + " requires a value")
                options.extend([target, sys.argv[index + 1]])
        return catalog_main(options)

    configuration = None
    parsed_regions = None
    initial_regions = None
    if "--expression-config" in sys.argv:
        raise ValueError("Mathematical configuration is historical test material; runtime grammar comes from the catalogue")
    if "--report-unsupported" in sys.argv:
        if method == "ast":
            from notation_catalog import build_expression_config
            from expression_document import parse_papers
            configuration = build_expression_config(configuration)
            parsed_regions = parse_papers(papers_target, configuration)
            from parser_diagnostics import coverage_report, display_report
            from notation_catalog import build_catalog
            catalogue = build_catalog(scan_available_smglom(quiet=True), configuration)
            if show_ast or "--report-unsupported" in sys.argv:
                display_report(coverage_report(parsed_regions, catalogue),
                               "--report-unsupported" in sys.argv)
            if "--report-unsupported" in sys.argv:
                return

    if parsed_regions is None and paper_option and method == "ast":
        # Parse and report failures even before a notation is selected.
        initial_config = None
        from notation_catalog import build_expression_config
        from expression_document import parse_papers
        initial_config = build_expression_config(initial_config)
        initial_regions = parse_papers(papers_target, initial_config)
        for region in initial_regions:
            if region.error and show_ast:
                print(format_region_failure(region))
        if not show_ast and any(r.error for r in initial_regions):
            print(f"Unparsed math regions: {sum(bool(r.error) for r in initial_regions)}; excluded from AST review. Details: --show-ast.")

    # ---------------------------------------------
    # STEP 1
    # User selects visible LaTeX notation
    # ---------------------------------------------

    while True:
        symbol = input("Enter a mathematical notation, semantic macro, or search term "
                       "(type ? to browse available notations): ").strip()
        if symbol != "?":
            break
        from notation_catalog import build_catalog, display_catalog
        display_catalog(build_catalog(scan_available_smglom(), configuration))

    if not symbol:

        print(
            "No symbol was entered."
        )

        return

    if method in {"regex", "hybrid"}:
        from notation_catalog import build_catalog, search_catalog
        entries = search_catalog(build_catalog(scan_available_smglom(quiet=True), configuration), symbol)
        return run_generic_review(symbol, entries, papers_dir=papers_target,
                                  expression_config=configuration, preview=preview,
                                  method=method, decision_file=decision_file, show_ast=show_ast, compact=not show_ast)

    from expression_parser import STRUCTURAL_TOKENS
    if symbol in STRUCTURAL_TOKENS:
        descriptions = {"^": "superscript", "_": "subscript", "%": "comment",
                        "#": "macro parameter", "{": "grouping", "}": "grouping"}
        print(f"This is TeX {descriptions.get(symbol, 'structural')} syntax handled by the expression parser, "
              "not a standalone semantic notation.")
        return

    generic_candidates = (find_expression_candidates(symbol, configuration)
                          if parsed_regions is not None else find_generic_candidates(symbol))
    from expression_document import find_source_expression_spans
    from notation_catalog import REGEX_LEXEME
    if generic_candidates or find_source_expression_spans(papers_target, symbol) or len(REGEX_LEXEME.findall(symbol)) > 1:
        review_options = {}
        if initial_regions is not None:
            review_options["parsed_regions"] = initial_regions
        if decision_file is not None:
            review_options["decision_file"] = decision_file
        if not show_ast:
            review_options["compact"] = True
        if preview:
            review_options["preview"] = True
        if show_ast:
            review_options["show_ast"] = True
        if scope_order != "innermost":
            review_options["scope_order"] = scope_order
        if configuration is None:
            if paper_option:
                run_generic_review(symbol, generic_candidates, papers_dir=papers_target,
                                   **review_options)
            else:
                run_generic_review(symbol, generic_candidates, **review_options)
        else:
            if paper_option:
                run_generic_review(symbol, generic_candidates, papers_dir=papers_target,
                                   expression_config=configuration, parsed_regions=parsed_regions,
                                   **review_options)
            else:
                run_generic_review(symbol, generic_candidates, expression_config=configuration,
                                   parsed_regions=parsed_regions, **review_options)
        return
    from notation_catalog import build_catalog, search_catalog, display_catalog
    matches = search_catalog(build_catalog(scan_available_smglom(quiet=True), configuration), symbol)
    status = None
    if matches:
        blockers = {item.get("classification", {}).get("annotation_blocker")
                    for item in matches}
        status = ("Real semantic candidates exist, but required argument mapping is incomplete."
                  if "missing_argument_mapping" in blockers else
                  "Semantic catalogue records exist, but they are not annotation-ready.")
    structural_config = configuration
    structural_regions = parsed_regions
    if structural_config is None:
        from notation_catalog import build_expression_config
        structural_config = build_expression_config()
    structural_review = run_structural_preview if preview else run_structural_review
    reviewed = structural_review(
            symbol, papers_target, structural_config, structural_regions,
            show_ast, scope_order, status, compact=not show_ast, decision_file=decision_file)
    if reviewed or not preview:
        return
    if matches:
        display_catalog(matches)
        print("These records need annotation metadata or a grammar adapter before review.")
    else:
        print("No matching notation was found in the loaded catalogue or configuration.")
    return



def choose_candidate(results):
    """
    Return a candidate, a non-executable review action, or None to quit.
    """

    while True:

        print()

        choice = input(
            ("Choose a semantic candidate by number, or " if results else "No suitable semantic candidate. ")
            + "[M] Provide a meaning  [U] Leave unresolved  [Q] Quit: "
        ).strip()

        if choice.lower() == "q":
            return None
        if choice.lower() in {"m", "u"}:
            return "meaning" if choice.lower() == "m" else "unresolved"

        if not choice.isdigit():
            print("Please enter a listed number, M, U, or Q.")
            continue

        number = int(choice)

        if (
            number < 1
            or number > len(results)
        ):
            print(
                f"Choose a number between "
                f"1 and {len(results)}."
            )
            continue

        return results[number - 1]


if __name__ == "__main__":
    main()
