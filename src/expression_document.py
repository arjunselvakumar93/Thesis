"""Parse every complete math region before annotation selection (Layer A)."""

from dataclasses import dataclass, replace
from pathlib import Path
from functools import lru_cache
from expression_parser import ExpressionParser, ParseError
from expression_parser import NotationRegistry
from expression_annotation import match_candidate, match_classification
import re
from expression_annotation import proposal_eligibility


MATH_ENVIRONMENTS = {
    "equation", "equation*", "align", "align*",
    "gather", "gather*", "multline", "multline*",
    "aligned", "alignedat", "eqnarray", "eqnarray*",
}
BEGIN_ENVIRONMENT = re.compile(r"\\begin\{([^{}]+)\}")


def _is_escaped(text, position):
    """Return whether the character at position has an odd backslash prefix."""
    backslashes = 0
    position -= 1
    while position >= 0 and text[position] == "\\":
        backslashes += 1
        position -= 1
    return backslashes % 2 == 1


def uncommented_prefix(line):
    """Keep escaped percent signs and stop at the first TeX comment."""
    for index, character in enumerate(line):
        if character == "%" and not _is_escaped(line, index):
            return line[:index]
    return line


def mask_latex_comments(source):
    """Replace comments with spaces while preserving every source offset."""
    masked = []
    for line in source.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        ending = line[len(content):]
        prefix = uncommented_prefix(content)
        masked.append(prefix + " " * (len(content) - len(prefix)) + ending)
    return "".join(masked)


def _find_unescaped(text, token, start):
    """Find a delimiter that is not escaped by a preceding backslash."""
    position = text.find(token, start)
    while position != -1:
        if not _is_escaped(text, position):
            return position
        position = text.find(token, position + len(token))
    return -1


def extract_math_regions(source):
    """Return math contents and their offsets in the original LaTeX source.

    Comments are masked before delimiter parsing, so commented delimiters never
    create regions. The returned offsets still index the unchanged source.
    """
    text = mask_latex_comments(source)
    regions = []
    position = 0

    while position < len(text):
        if text.startswith(r"\(", position) and not _is_escaped(text, position):
            closing = _find_unescaped(text, r"\)", position + 2)
            if closing != -1:
                regions.append({"text": text[position + 2:closing], "start": position + 2})
                position = closing + 2
                continue

        if text.startswith(r"\[", position) and not _is_escaped(text, position):
            closing = _find_unescaped(text, r"\]", position + 2)
            if closing != -1:
                regions.append({"text": text[position + 2:closing], "start": position + 2})
                position = closing + 2
                continue

        environment = BEGIN_ENVIRONMENT.match(text, position)
        if environment and not _is_escaped(text, position):
            name = environment.group(1)
            if name in MATH_ENVIRONMENTS:
                closing_token = rf"\end{{{name}}}"
                content_start = environment.end()
                closing = text.find(closing_token, content_start)
                if closing != -1:
                    regions.append({"text": text[content_start:closing], "start": content_start,
                                    "environment": name})
                    position = closing + len(closing_token)
                    continue

        if text[position] == "$" and not _is_escaped(text, position):
            delimiter = "$$" if text.startswith("$$", position) else "$"
            content_start = position + len(delimiter)
            closing = _find_unescaped(text, delimiter, content_start)
            if closing != -1:
                regions.append({"text": text[content_start:closing], "start": content_start})
                position = closing + len(delimiter)
                continue

        position += 1

    return regions


def _source_location(source, offset):
    """Map an absolute source offset to a one-based line and column."""
    line_start = source.rfind("\n", 0, offset) + 1
    line_end = source.find("\n", offset)
    if line_end == -1:
        line_end = len(source)
    original_line = source[line_start:line_end].rstrip("\r")
    return source.count("\n", 0, offset) + 1, offset - line_start + 1, original_line


def find_source_expression_spans(papers_dir, query):
    """Locate exact mathematical source text at lexical boundaries, without parsing."""
    from notation_catalog import REGEX_LEXEME
    base = Path(papers_dir)
    paths = [base] if base.is_file() else sorted(base.rglob("*.tex"))
    found = []
    if not query:
        return found
    for path in paths:
        source = path.read_bytes().decode("utf-8")
        for region in extract_math_regions(source):
            start, end = region["start"], region["start"] + len(region["text"])
            tokens = list(REGEX_LEXEME.finditer(region["text"]))
            starts, ends = {start + t.start() for t in tokens}, {start + t.end() for t in tokens}
            position = source.find(query, start, end)
            while position != -1:
                if position in starts and position + len(query) in ends:
                    found.append((path, position, position + len(query)))
                position = source.find(query, position + 1, end)
    return found


def find_regex_occurrences(source, patterns, file=None):
    """Match flat compiled notation without parsing or reading balanced groups.

    All returned offsets are absolute, half-open Python string offsets into
    the unchanged input. Equal scopes/bindings share semantic candidates;
    overlapping scopes and different bindings remain separate hypotheses.
    """
    return _find_notation_occurrences(source, patterns, file)


HYBRID_PROFILE = "hybrid-v1.1:explicit-groups;argument_chars=4096,sequence=32;no-head-group-or-script-cuts-or-precedence-inference"


def _hybrid_argument(text, position, kind, closing=None):
    """Return bounded surface/content spans using existing TeX group readers."""
    from smglom_notation_extractor import read_group
    from notation_catalog import (read_simple_tex_argument, _balanced, REGEX_TOKEN,
                                  REGEX_LEXEME, REGEX_ARGUMENT_BOUNDARY)
    window = text[position:position + 4096]
    if not window:
        return None
    if kind == "delimited":
        starts = {token.start() for token in REGEX_LEXEME.finditer(window)}
        end = next((m.start() for m in re.finditer(closing, window)
                    if m.start() in starts and _balanced(window[:m.start()])), None)
        if end is None:
            return None
        left, right = position, position + end
    elif window[0] == "{" or (kind == "token" and window[0] in "(["):
        pairs = {"{": "}", "(": ")", "[": "]"}
        value, end = read_group(window, 0, window[0], pairs[window[0]])
        if value is None:
            return None
        left, right = position + (window[0] == "{"), position + end - (window[0] == "{")
    else:
        value, end = read_simple_tex_argument(window, 0)
        token = re.compile(REGEX_TOKEN).match(window)
        if value is None or token is None or token.end() != end:
            return None
        left, right = position, position + end
    surface = window[:end]
    if not text[left:right].strip() or not _balanced(surface) or any(
            REGEX_ARGUMENT_BOUNDARY.fullmatch(token.group()) for token in REGEX_LEXEME.finditer(surface)):
        return None
    return position, position + end, left, right


def _hybrid_match(text, pattern, start, read_argument):
    from notation_catalog import REGEX_SPACE, _balanced
    space = re.compile(REGEX_SPACE)
    parts = pattern["match_parts"]
    structured = pattern["sequence"] or len(parts) > 1
    if pattern["sequence"] or parts[0]["kind"] == "argument":
        content_start = space.match(text, start).end()
        prefix = re.sub(REGEX_SPACE + r"$", "", text[:content_start])
        previous = len(prefix) - 1
        if structured and previous >= 0 and text[previous] in "_^" and not _is_escaped(text, previous):
            return None
        if text[content_start:content_start + 1] in {"(", "["}:
            if re.search(r"(?:\\[A-Za-z]+|[^\W_]+)$", prefix):
                return None
            if structured and previous >= 0 and text[previous] in "})]" and not _is_escaped(text, previous):
                return None
    position, captures = start, {}
    if pattern["sequence"]:
        arguments = []
        while len(arguments) < 32:
            argument = read_argument(position, "token")
            if argument is None:
                return None
            arguments.append(argument)
            position = argument[1]
            separator = re.compile(pattern["separator_regex"]).match(text, space.match(text, position).end())
            if separator is None or len(arguments) == 32:
                break
            position = space.match(text, separator.end()).end()
        if len(arguments) < 2:
            return None
    else:
        for index, part in enumerate(parts):
            position = space.match(text, position).end()
            if part["kind"] == "literal":
                literal = re.compile(part["regex"]).match(text, position)
                if literal is None:
                    return None
                position = literal.end()
                continue
            closing = parts[index + 1]["regex"] if part["argument_kind"] == "delimited" else None
            argument = read_argument(position, part["argument_kind"], closing)
            if argument is None:
                return None
            slot = part["slot"]
            if slot in captures and text[argument[0]:argument[1]] != text[captures[slot][0]:captures[slot][1]]:
                return None
            captures.setdefault(slot, argument)
            position = argument[1]
        arguments = [captures[slot] for slot in pattern["slots"]]
    if structured and (pattern["sequence"] or (parts[-1]["kind"] == "argument" and parts[-1]["argument_kind"] == "token")):
        following = space.match(text, position).end()
        if text[following:following + 1] in {"_", "^"}:
            return None
    return (position, arguments) if _balanced(text[start:position]) else None


def find_hybrid_occurrences(source, patterns, file=None):
    """Detect compiled notation, reading explicit balanced arguments without an AST."""
    if any(p["regex"] and "match_parts" not in p for p in patterns):
        raise ValueError("Recompile notation to obtain the hybrid match plan")
    return _find_notation_occurrences(source, patterns, file, hybrid=True)


def _find_notation_occurrences(source, patterns, file, hybrid=False):
    from notation_catalog import REGEX_FLAT, REGEX_LEXEME, REGEX_ARGUMENT_BOUNDARY, REGEX_PROFILE, REGEX_SPACE
    if any(pattern.get("profile") != REGEX_PROFILE for pattern in patterns):
        raise ValueError("Regex profile mismatch; recompile patterns for the current matcher")
    unbrace = re.compile(r"\{(?P<value>" + REGEX_FLAT + r")\}")
    space = re.compile(REGEX_SPACE)
    occurrences = {}
    for number, region in enumerate(extract_math_regions(source), 1):
        text, base = region["text"], region["start"]
        tokens = list(REGEX_LEXEME.finditer(text))
        starts = {token.start() for token in tokens}
        ends = {token.end() for token in tokens}
        positions = sorted(starts)
        if hybrid:
            @lru_cache(maxsize=None)
            def read_argument(position, kind, closing=None):
                return _hybrid_argument(text, position, kind, closing)
        for pattern in patterns:
            if not pattern["regex"]:
                continue
            if hybrid:
                parts = pattern["match_parts"]
                anchor = pattern["separator_regex"] if pattern["sequence"] else next(
                    (part["regex"] for part in parts if part["kind"] == "literal"), None)
                if anchor and re.search(anchor, text) is None:
                    continue
                leading = re.compile(parts[0]["regex"]) if parts and parts[0]["kind"] == "literal" else None
            else:
                compiled = re.compile(pattern["regex"])
            # Trying token starts preserves overlapping occurrences. finditer
            # alone would skip a second match starting inside a first one.
            for position in positions:
                if hybrid:
                    if leading and leading.match(text, space.match(text, position).end()) is None:
                        continue
                    match = _hybrid_match(text, pattern, position, read_argument)
                    if match is None or match[0] not in ends:
                        continue
                    finish, arguments_with_spans = match
                    captures = [(a, b) for a, b, _, _ in arguments_with_spans]
                    argument_spans = [(base + a, base + b) for _, _, a, b in arguments_with_spans]
                else:
                    match = compiled.match(text, position)
                    if match is None or match.end() not in ends:
                        continue
                    finish = match.end()
                    if pattern["sequence"]:
                        captures = [item.span("item") for item in re.finditer(
                            pattern["sequence_item_regex"], match.group("sequence"))]
                        captures = [(a + match.start("sequence"), b + match.start("sequence"))
                                    for a, b in captures]
                    else:
                        captures = [match.span("slot" + str(slot)) for slot in pattern["slots"]]
                    argument_spans = []
                    for left, right in captures:
                        braced = unbrace.fullmatch(text[left:right])
                        if braced is not None:
                            left, right = left + braced.start("value"), left + braced.end("value")
                        argument_spans.append((base + left, base + right))
                arguments = [source[left:right] for left, right in argument_spans]
                if not hybrid:
                    # Validate masked captures rather than original comment text.
                    masked_arguments = [text[left - base:right - base] for left, right in argument_spans]
                    if any(not argument.strip() or any(REGEX_ARGUMENT_BOUNDARY.fullmatch(token.group())
                           for token in REGEX_LEXEME.finditer(argument)) for argument in masked_arguments):
                        continue
                start, end = base + position, base + finish
                argument_slots = ([1] * len(arguments) if pattern["sequence"] else pattern["slots"])
                key = (start, end, tuple(argument_spans), tuple(argument_slots), pattern["sequence"])
                if key not in occurrences:
                    line, column, _ = _source_location(source, start)
                    occurrences[key] = {
                        "file": str(file) if file is not None else None,
                        "region": number, "math_region_start": base,
                        "original_expression": source[base:base + len(text)],
                        "start": start, "end": end, "line": line, "column": column,
                        "matched_source": source[start:end], "arguments": arguments,
                        "argument_spans": argument_spans, "argument_slots": argument_slots,
                        "argument_surfaces": [source[base + a:base + b] for a, b in captures],
                        "semantic_candidates": [],
                        "annotation_ready": False, "ambiguous": False,
                        "reasons": [], "patterns": []}
                occurrence = occurrences[key]
                entry = pattern["entry"]
                candidate = {key: entry.get(key) for key in ("repository", "module", "macro")}
                if candidate["macro"] and candidate not in occurrence["semantic_candidates"]:
                    occurrence["semantic_candidates"].append(candidate)
                occurrence["patterns"].append({key: pattern[key] for key in (
                    "pattern_id", "template", "regex", "status", "reasons", "specificity", "score")})
                occurrence["patterns"][-1]["provenance"] = {
                    key: entry.get(key) for key in ("repository", "module", "macro", "file", "line")}
                if hybrid:
                    occurrence.update(method="hybrid", matching_profile=HYBRID_PROFILE, compiler_profile=REGEX_PROFILE)
                    occurrence["patterns"][-1]["reasons"] = [
                        "balanced_explicit_arguments", "no_precedence_validation",
                        *[r for r in pattern["reasons"] if r not in {"flat_lexical_scope_only", "nesting_unsupported", "no_precedence_validation"}]]
                occurrence["annotation_ready"] |= pattern["status"] == "annotation-capable"
                occurrence["ambiguous"] = len(occurrence["semantic_candidates"]) > 1
                occurrence["reasons"] = list(dict.fromkeys(
                    occurrence["reasons"] + occurrence["patterns"][-1]["reasons"]
                    + (["multiple_semantic_identities"] if occurrence["ambiguous"] else [])))
    scopes = {}
    for occurrence in occurrences.values():
        scopes.setdefault((occurrence["start"], occurrence["end"]), []).append(occurrence)
    for hypotheses in scopes.values():
        if len(hypotheses) > 1:
            for occurrence in hypotheses:
                occurrence["ambiguous"] = True
                occurrence["reasons"].append("competing_argument_bindings")
    return list(occurrences.values())


def find_regex_review_matches(papers_dir, patterns, pattern_ids=None, method="regex"):
    """Adapt anchored regex or hybrid hypotheses to shared review/validation."""
    from notation_catalog import REGEX_PROFILE, REGEX_LEXEME
    if method not in {"regex", "hybrid"}:
        raise ValueError("Notation review method must be regex or hybrid")
    matcher = find_hybrid_occurrences if method == "hybrid" else find_regex_occurrences
    macros = {p["entry"]["macro"] for p in patterns if p["entry"].get("macro")}
    semantic_command = re.compile(r"\\(?:" + "|".join(re.escape(m) for m in sorted(macros))
                                  + r")(?![A-Za-z])") if macros else None
    active = {p["pattern_id"]: p for p in patterns if p["regex"]
              and p["specificity"]["literal_tokens"] > 0
              and (pattern_ids is None or p["pattern_id"] in pattern_ids)}
    base = Path(papers_dir)
    paths = [base] if base.is_file() else sorted(base.rglob("*.tex"))
    matches = []
    for path in paths:
        source = path.read_bytes().decode("utf-8")
        protected = {number for number, region in enumerate(extract_math_regions(source), 1)
                     if semantic_command and any(semantic_command.fullmatch(token.group())
                         for token in REGEX_LEXEME.finditer(region["text"]))}
        for occurrence in matcher(source, list(active.values()), path):
            if occurrence["region"] in protected:
                continue
            candidates = []
            roles = [f"argument_{number}" for number in range(1, len(occurrence["arguments"]) + 1)]
            for hit in occurrence["patterns"]:
                if hit["status"] != "annotation-capable":
                    continue
                pattern = active[hit["pattern_id"]]
                entry = pattern["entry"]
                candidates.append({**entry,
                    "matched_visible_notation": occurrence["matched_source"],
                    "regex_pattern_id": pattern["pattern_id"],
                    "classification": {"pattern_type": "regex", "grammar_adapter": "RegexPattern",
                                       "argument_roles": roles}})
            line, column, context = _source_location(source, occurrence["start"])
            matches.append({**occurrence, "file": path, "method": method,
                "compiler_profile": REGEX_PROFILE, "pattern_type": "regex",
                "classification": {"pattern_type": "regex", "grammar_adapter": "RegexPattern",
                                   "structural_name": "balanced notation" if method == "hybrid" else "lexical notation",
                                   "argument_roles": roles},
                "source_start": occurrence["start"], "source_end": occurrence["end"],
                "source_expression": occurrence["matched_source"],
                "matched_expression": occurrence["matched_source"],
                "matched_visible_notation": occurrence["matched_source"],
                "full_math_region": occurrence["original_expression"], "document_source": source,
                "line": line, "column": column, "text": context, "structural_node": True,
                "argument_roles": roles, "regex_candidates": candidates,
                "specificity": max(hit["score"] for hit in occurrence["patterns"])})
    return matches


def regex_diagnostic_report(entries, paper):
    """Measure lexical match coverage, never semantic accuracy; write nothing."""
    from collections import Counter, defaultdict
    from time import perf_counter
    from notation_catalog import compile_regex_catalog, REGEX_PROFILE
    paper = Path(paper)
    source = paper.read_bytes().decode("utf-8")
    started = perf_counter()
    patterns = compile_regex_catalog(entries)
    compilation_seconds = perf_counter() - started
    started = perf_counter()
    occurrences = find_regex_occurrences(source, patterns, paper)
    matching_seconds = perf_counter() - started
    identities = defaultdict(set)
    for pattern in patterns:
        if pattern["regex"]:
            entry = pattern["entry"]
            if entry.get("macro"):
                identities[pattern["regex"]].add(tuple(entry.get(key)
                    for key in ("repository", "module", "macro")))
    counts = Counter(pattern["status"] for pattern in patterns)
    examples, selected_templates = [], set()
    # Actual paper examples, chosen for distinct templates rather than meaning.
    for occurrence in occurrences:
        template = occurrence["patterns"][0]["template"]
        if template not in selected_templates:
            examples.append(occurrence)
            selected_templates.add(template)
        if len(examples) == 12:
            break
    matched_regions = {occurrence["region"] for occurrence in occurrences}
    capable_regions = {occurrence["region"] for occurrence in occurrences if occurrence["annotation_ready"]}
    regions = extract_math_regions(source)
    unmatched = [{"region": number, "start": region["start"],
                  "expression": source[region["start"]:region["start"] + len(region["text"])],
                  "reason": "no_supported_regex_match; no semantic correctness conclusion"}
                 for number, region in enumerate(regions, 1) if number not in matched_regions]
    restricted = [{"region": number, "start": region["start"],
                   "expression": source[region["start"]:region["start"] + len(region["text"])],
                   "reason": "no_annotation_capable_lexical_match; recognition is not annotation"}
                  for number, region in enumerate(regions, 1) if number not in capable_regions]
    return {
        "method": "regex", "profile": REGEX_PROFILE, "paper": str(paper),
        "measurement": "lexical match coverage, not semantic accuracy",
        "offsets": "absolute half-open Python string offsets in the original UTF-8-decoded source",
        "catalogue": {"total": len(patterns), "compiled": sum(bool(p["regex"]) for p in patterns),
                      "annotation_capable": counts["annotation-capable"],
                      "recognition_only": counts["recognition-only"], "unsupported": counts["unsupported"],
                      "unsupported_reasons": dict(Counter(reason for p in patterns
                          if not p["regex"] for reason in p["reasons"])),
                      "restricted_reasons": dict(Counter(reason for p in patterns
                          if p["status"] == "recognition-only" for reason in p["reasons"]
                          if reason not in {"flat_lexical_scope_only", "nesting_unsupported", "no_precedence_validation"})),
                      "unique_compiled_patterns": len({p["regex"] for p in patterns if p["regex"]}),
                      "patterns_with_multiple_semantic_identities": sum(len(values) > 1 for values in identities.values()),
                      "compilation_seconds": compilation_seconds},
        "matching": {"regions": len(regions), "regions_with_matches": len(matched_regions),
                     "regions_with_annotation_capable_matches": len(capable_regions),
                     "occurrences": len(occurrences),
                     "annotation_capable_occurrences": sum(o["annotation_ready"] for o in occurrences),
                     "recognition_only_occurrences": sum(not o["annotation_ready"] for o in occurrences),
                     "ambiguous_occurrences": sum(o["ambiguous"] for o in occurrences),
                     "matching_seconds": matching_seconds},
        "examples": examples, "unmatched_examples": unmatched[:10],
        "restricted_examples": restricted[:10],
        "patterns": [{**{key: value for key, value in p.items() if key != "entry"},
                      "provenance": {key: p["entry"].get(key) for key in
                                     ("repository", "module", "macro", "file", "line")}}
                     for p in patterns]}


PHYSICAL_LINE_BREAK = re.compile(r"[ \t\r]*\n[ \t\r]*")


def normalize_math_expression(value):
    """Replace source-formatting line breaks with one mathematical space."""
    return PHYSICAL_LINE_BREAK.sub(" ", value)


def _without_alignment_markers(text):
    """Remove unescaped TeX layout tabs from display text, never from source spans."""
    import re
    return re.sub(r"(?<!\\)&", "", text)


@dataclass(frozen=True)
class ParsedRegion:
    source: str
    start: int
    end: int
    tree: object = None
    error: str = ""
    file: object = None
    diagnostic: object = None



def parse_math_regions(source, registry, file=None):
    """Keep original source and document offsets, including comments/newlines."""
    results = []
    parser = ExpressionParser(registry=registry)
    for region in extract_math_regions(source):
        start, end = region["start"], region["start"] + len(region["text"])
        try:
            content = source[start:end]
            if region.get("environment") in registry.alignment_environments:
                tree = _parse_alignment(content, parser, region["environment"])
            else:
                tree = parser.parse(content)
            results.append(ParsedRegion(source, start, end, tree, file=file))
        except ParseError as error:
            results.append(ParsedRegion(source, start, end, error=str(error), file=file,
                                        diagnostic={"category": error.category,
                                                    "position": error.position, "token": error.token}))
    return results


def _rebase_tree(node, source, offset):
    return replace(node, start=node.start + offset, end=node.end + offset,
                   operator_start=(node.operator_start + offset if node.operator_start >= 0 else -1),
                   source=source,
                   children=tuple(_rebase_tree(child, source, offset) for child in node.children))


def _alignment_row_spans(text):
    """Split top-level TeX rows without assigning semantics to the separator."""
    start, depth, index = 0, 0, 0
    while index < len(text):
        if text[index] in "{([":
            depth += 1
        elif text[index] in "})]" and depth:
            depth -= 1
        elif depth == 0 and text.startswith(r"\\", index):
            yield start, index
            index += 2
            start = index
            continue
        index += 1
    yield start, len(text)


def _parse_alignment(text, parser, environment):
    def parse_row(masked, offset):
        try:
            return _rebase_tree(parser.parse("".join(masked)), text, offset)
        except ParseError as error:
            # The parser's diagnostic is local to this row, not the region.
            if error.position is not None:
                error.position += offset
            error.args = (re.sub(r"offset (\d+)",
                                 lambda match: f"offset {int(match.group(1)) + offset}",
                                 str(error)),)
            raise

    rows = []
    spans = list(_alignment_row_spans(text))
    index = 0
    while index < len(spans):
        raw_start, raw_end = spans[index]
        left = raw_start
        while left < raw_end and text[left].isspace():
            left += 1
        right = raw_end
        while right > left and text[right - 1].isspace():
            right -= 1
        if left == right:
            index += 1
            continue
        masked = list(text[left:right])
        for position, character in enumerate(masked):
            if character == "&" and (position == 0 or masked[position - 1] != "\\"):
                masked[position] = " "
        try:
            expression = parse_row(masked, left)
        except ParseError as error:
            if error.category != "incomplete_expression" or index + 1 >= len(spans):
                raise
            # A TeX row break may format one logical expression across lines.
            # Preserve offsets by masking the separator instead of deleting it.
            next_end = spans[index + 1][1]
            masked = list(text[left:next_end])
            for position, character in enumerate(masked):
                if character == "&" and (position == 0 or masked[position - 1] != "\\"):
                    masked[position] = " "
            for position in range(len(masked) - 1):
                if masked[position] == "\\" and masked[position + 1] == "\\":
                    masked[position] = masked[position + 1] = " "
            expression = parse_row(masked, left)
            right = next_end
            index += 1
        row = ExpressionParser._node(parser, "Row", left, right, "row", (expression,),
                                     roles=("expression",))
        rows.append(replace(row, source=text))
        index += 1
    if not rows:
        raise ParseError("Alignment environment contains no mathematical rows")
    container = ExpressionParser._node(parser, "Alignment", 0, len(text), environment, rows,
                                       roles=tuple("row" for _ in rows),
                                       metadata={"environment": environment})
    return replace(container, source=text)


def parse_papers(papers_dir, configuration):
    registry = NotationRegistry.from_config(configuration)
    target = Path(papers_dir)
    paths = [target] if target.is_file() else sorted(target.rglob("*.tex"))
    return [region for path in paths
            for region in parse_math_regions(path.read_bytes().decode("utf-8"), registry, path)]


def find_ast_occurrences(regions, classification, configuration, candidate=None):
    registry = NotationRegistry.from_config(configuration)
    occurrences = []
    for region in regions:
        if region.tree is None:
            continue
        rule = dict(classification)
        if rule.get("pattern_type") == "sequence":
            rule["maximal_sequence"] = True
        if candidate is None:
            matches = match_classification(region.tree, rule, registry)
        else:
            structural_candidate = dict(candidate, classification=rule)
            matches = match_candidate(region.tree, structural_candidate, registry)
        for match in matches:
            eligibility = proposal_eligibility(region.tree, match["start"], match["end"])
            if not eligibility["eligible"]:
                continue
            start, end = region.start + match["start"], region.start + match["end"]
            line, column, text = _source_location(region.source, start)
            match["source_start"], match["source_end"] = start, end
            match["document_source"] = region.source
            match["source_expression"] = region.source[start:end]
            match["math_region_start"], match["math_region_end"] = region.start, region.end
            match["full_math_region"] = region.source[region.start:region.end]
            containing = [node for node in region.tree.walk()
                          if node.start <= match["start"] and node.end >= match["end"]]
            match["ast_depth"] = max(0, len(containing) - 1)
            node = min(containing, key=lambda item: item.end - item.start) if containing else None
            if node is not None:
                # Keep the public match schema serializable.  Review range
                # selection also needs the live node, so retain it under a
                # private runtime-only key instead of changing ``ast_node``.
                match["_ast_node_object"] = node
                match["region_tree"] = region.tree
                if (not match.get("argument_roles")
                        and len(node.roles) == len(match.get("arguments", ()))):
                    match["argument_roles"] = list(node.roles)
                def describe(item, indent=0):
                    value = f"({item.value})" if item.value else ""
                    lines = ["  " * indent + item.kind + value]
                    for child in item.children:
                        lines.extend(describe(child, indent + 1))
                    return lines
                match["ast_debug"] = "\n".join(describe(node))
            match["matched_expression"] = normalize_math_expression(
                _without_alignment_markers(mask_latex_comments(match["matched_expression"])))
            match["arguments"] = [normalize_math_expression(
                _without_alignment_markers(mask_latex_comments(arg))) for arg in match["arguments"]]
            occurrences.append(dict(match, file=region.file, line=line, column=column, text=text,
                                    proposal_eligibility=eligibility))
    return occurrences


def find_structural_occurrences(regions, query, configuration, semantic_status=None):
    """Find exact source/head AST nodes without assigning semantic meaning."""
    registry = NotationRegistry.from_config(configuration)
    query = query.strip()
    occurrences, seen = [], set()

    def ungroup(node):
        if node.kind == "GroupedExpression" and node.value in {"{", "[", "("}:
            return node.text[1:-1]
        return node.text

    def structure_name(node):
        configured = configuration.get("review_labels", {}).get(node.value)
        if configured:
            label = configured
        elif getattr(node.metadata, "name", ""):
            label = node.metadata.name
        else:
            label = {
                "SymbolAtom": "symbol",
                "ScriptedExpression": "scripted expression",
                "OpaqueCommandApplication": "opaque command application",
                "FunctionApplication": "function application",
                "BigOperatorApplication": "big operator application",
                "BinderApplication": "binder application",
                "BoundExpression": "bound expression",
                "EnvironmentExpression": "environment",
                "BinaryOperator": "binary operator",
                "NaryOperator": "operator sequence",
                "UncertainOperatorChain": "uncertain operator chain",
                "UnaryOperator": "unary operator",
                "Command": "command application",
            }.get(node.kind, node.kind.replace("_", " ").lower())
        if node.kind == "NaryOperator" and len(node.children) > 2 and "sequence" not in label:
            label += " sequence"
        return label

    for region in regions:
        if region.tree is None:
            continue
        for node in region.tree.walk():
            if node.kind in {"Row", "Cell", "GroupedExpression",
                             "OpaqueEnvironmentBody"}:
                continue
            exact = node.text == query
            if node.kind in {"Atom", "Number"} and not exact:
                continue
            head = node.value == query or node.notation == query
            name = structure_name(node).casefold() == query.casefold()
            if not (exact or head or name):
                continue
            start, end = region.start + node.start, region.start + node.end
            key = (str(region.file), start, end, node.kind, node.value)
            if key in seen:
                continue
            seen.add(key)
            roles = list(node.roles)
            arguments = [ungroup(child) for child in node.children]
            if node.kind in {"BinaryOperator", "NaryOperator"} and not roles:
                roles = (["left", "right"] if len(arguments) == 2 else
                         [f"argument_{index}" for index in range(1, len(arguments) + 1)])
            line, column, text = _source_location(region.source, start)
            rule = {
                "pattern_type": "structural",
                "node_kind": node.kind,
                "structural_name": structure_name(node),
                "semantic_unavailable_status": (semantic_status
                    or configuration.get("review_unavailable_status", {}).get(node.value)
                    or "No semantic mapping is available in the loaded catalogue or configuration."),
            }
            if node.kind == "ScriptedExpression":
                rule["review_argument_labels"] = {"_": "subscript", "^": "exponent"}
            occurrences.append({
                "file": region.file, "line": line, "column": column, "text": text,
                "source_start": start, "source_end": end,
                "source_expression": region.source[start:end],
                "matched_expression": region.source[start:end],
                "arguments": arguments, "argument_roles": roles,
                "pattern_type": "structural", "classification": rule,
                "math_region_start": region.start, "math_region_end": region.end,
                "full_math_region": region.source[region.start:region.end],
                "document_source": region.source,
                "ast_depth": max(0, sum(1 for parent in region.tree.walk()
                                         if parent.start <= node.start and parent.end >= node.end) - 1),
                "ast_debug": f"{node.kind}({node.value})",
                "structural_node": True,
                "proposal_eligibility": {"eligible": True},
                "ast_node": {
                    "kind": node.kind, "value": node.value,
                    "start": node.start, "end": node.end, "text": node.text,
                    "roles": list(node.roles),
                },
                "_ast_node_object": node, "region_tree": region.tree,
            })
    return occurrences
