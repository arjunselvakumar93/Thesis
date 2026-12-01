"""Small fixture helpers exercising the production AST parser and matcher."""
import json
from functools import lru_cache
from pathlib import Path

from expression_document import parse_papers, find_ast_occurrences, normalize_math_expression
from expression_parser import ExpressionParser, ParseError
from expression_parser import NotationRegistry
from notation_catalog import build_expression_config
from expression_annotation import match_classification


@lru_cache(maxsize=1)
def default_config():
    path = Path(__file__).resolve().parents[1] / 'expression-config.example.json'
    return build_expression_config(json.loads(path.read_text(encoding='utf-8-sig')))


def scan_rule(rule, path):
    config = rule.get('expression_config') or default_config()
    return find_ast_occurrences(parse_papers(path, config), rule, config)


def match_rule(source, rule):
    config = rule.get('expression_config') or default_config()
    registry = NotationRegistry.from_config(config)
    try:
        tree = ExpressionParser(registry=registry).parse(source)
    except ParseError:
        return []
    matches = match_classification(tree, rule, registry)
    for match in matches:
        match['matched_expression'] = normalize_math_expression(match['matched_expression'])
        match['arguments'] = [normalize_math_expression(arg) for arg in match['arguments']]
    return matches


# Historical synthetic metadata is isolated here for structural fixture tests.
def fixture_candidates(symbol, configuration, records=None):
    """Expose explicit semantic mappings without baking notation names into UI."""
    registry = NotationRegistry.from_config(configuration)
    candidates = []
    for fixity in ("infix", "prefix", "postfix"):
        op = registry.operators.get((symbol, fixity))
        if op is None or not op.semantic_macro:
            continue
        pattern = "sequence" if op.arity == "variable" else "binary_infix" if fixity == "infix" else "unary"
        classification = {"pattern_type": pattern,
                          "separator" if pattern == "sequence" else "operator": op.token,
                          "argument_count": 2 if fixity == "infix" else 1,
                          "fixity": fixity}
        label = configuration.get("review_labels", {}).get(op.token)
        if label:
            classification["structural_name"] = label
        candidates.append({"macro": op.semantic_macro, "name": op.semantic_macro,
                           "args": "a" if op.arity == "variable" else str(op.arity),
                           "module": None, "repository": None,
                           "classification": classification, "record": None,
                           "semantic_source": op.source, "source": op.source})
    query = symbol.lstrip("\\").lower()
    for spec in registry.bound_constructs.values():
        searchable = (spec.token.lstrip("\\").lower(), spec.semantic_macro.lower())
        if not spec.semantic_macro or not any(query in value for value in searchable):
            continue
        roles = spec.semantic_argument_roles
        available = set(spec.scripts.values()) | set(spec.leading_roles)
        if spec.body_role:
            available.add(spec.body_role)
        available.add(spec.trailing_role)
        ready = bool(roles) and set(roles) <= available
        classification = {"pattern_type": "bound_construct", "token": spec.token,
                          "node_kind": spec.node_kind, "argument_roles": list(roles),
                          "argument_count": len(roles), "grammar_supported": True,
                          "annotation_ready": ready,
                          **({} if ready else {"annotation_blocker": "missing_argument_mapping"})}
        candidates.append({"macro": spec.semantic_macro, "name": spec.name or spec.semantic_macro,
                           "args": str(len(roles)), "module": spec.semantic_module or None,
                           "repository": spec.semantic_repository or None,
                           "classification": classification, "record": None,
                           "semantic_source": spec.source, "source": spec.source})
    return list({(c["macro"], c.get("module"), c.get("repository")): c
                 for c in reversed(candidates)}.values())


def development_catalogue(test_class):
    """Keep legacy regression inputs fixed while runtime discovery remains open."""
    previous_setup = test_class.setUpClass.__func__

    @classmethod
    def set_up_class(cls):
        from contextlib import ExitStack
        from unittest.mock import patch
        import smglom_notation_extractor as extractor
        import smglom_dependencies as dependencies
        import notation_catalog as catalogue
        actual = extractor.discover_repositories
        fixture_root = Path(__file__).resolve().parents[1] / "reference"

        def discover(reference_dir=None):
            repositories = actual(reference_dir)
            if reference_dir is None or Path(reference_dir).resolve() == fixture_root.resolve():
                return {name: path for name, path in repositories.items()
                        if name in {"arithmetics", "mv"}}
            return repositories

        context = ExitStack()
        cls.addClassCleanup(context.close)
        for module in (extractor, dependencies, catalogue):
            context.enter_context(patch.object(module, "discover_repositories", side_effect=discover))
        previous_setup(cls)

    test_class.setUpClass = set_up_class
    return test_class
