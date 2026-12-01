"""Search discovered semantic declarations using the shared catalogue."""
from notation_catalog import build_catalog, search_catalog, _arity
from smglom_notation_extractor import scan_available_smglom
from review_workflow import main


def find_symbol_definitions(symbol, required_args=None):
    entries = search_catalog(build_catalog(scan_available_smglom(quiet=True)), symbol)
    results = []
    for entry in entries:
        if not entry.get("resolved") or not entry.get("macro"):
            continue
        if required_args is not None:
            try:
                if _arity(entry.get("args")) != int(required_args):
                    continue
            except (TypeError, ValueError):
                continue
        results.append(dict(entry, source_type=entry["record"]["declaration_type"]))
    return results


if __name__ == "__main__":
    main()
