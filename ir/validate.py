#!/usr/bin/env python3
"""
Validates a PipeForge IR JSON file against the schema and checks semantic
constraints that JSON Schema alone cannot express (e.g. edge references).

Usage:
    python ir/validate.py ir/examples/fraud_detection.json
    python ir/validate.py ir/examples/fraud_detection.json --quiet
"""
import argparse
import json
import sys
from pathlib import Path

try:
    import jsonschema
except ImportError:
    print("error: jsonschema not installed. Run: pip install jsonschema", file=sys.stderr)
    sys.exit(2)

SCHEMA_PATH = Path(__file__).parent / "schema.json"


def load_schema() -> dict:
    with open(SCHEMA_PATH) as f:
        return json.load(f)


def validate_schema(ir: dict, schema: dict) -> list[str]:
    errors = []
    validator = jsonschema.Draft7Validator(schema)
    for error in sorted(validator.iter_errors(ir), key=lambda e: list(e.path)):
        path = " -> ".join(str(p) for p in error.absolute_path) or "(root)"
        errors.append(f"  schema: [{path}] {error.message}")
    return errors


def validate_semantics(ir: dict) -> list[str]:
    """Checks constraints that JSON Schema cannot express."""
    errors = []
    nodes = ir.get("nodes", [])

    node_ids = set()
    for node in nodes:
        nid = node.get("id")
        if nid in node_ids:
            errors.append(f"  semantic: duplicate node id '{nid}'")
        node_ids.add(nid)

    for node in nodes:
        for upstream in node.get("inputs", []):
            if upstream not in node_ids:
                errors.append(
                    f"  semantic: node '{node['id']}' references unknown input '{upstream}'"
                )

    types = {n["id"]: n["type"] for n in nodes if "id" in n and "type" in n}
    has_source = any(t == "source" for t in types.values())
    has_sink = any(t == "sink" for t in types.values())
    if not has_source:
        errors.append("  semantic: pipeline must have at least one source node")
    if not has_sink:
        errors.append("  semantic: pipeline must have at least one sink node")

    # Detect cycles via DFS
    edges: dict[str, list[str]] = {n["id"]: n.get("inputs", []) for n in nodes if "id" in n}
    visited: set[str] = set()
    in_stack: set[str] = set()

    def has_cycle(node_id: str) -> bool:
        visited.add(node_id)
        in_stack.add(node_id)
        for upstream in edges.get(node_id, []):
            if upstream not in visited:
                if has_cycle(upstream):
                    return True
            elif upstream in in_stack:
                return True
        in_stack.discard(node_id)
        return False

    for nid in edges:
        if nid not in visited:
            if has_cycle(nid):
                errors.append("  semantic: pipeline graph contains a cycle")
                break

    return errors


def validate_ir(path: str) -> tuple[bool, list[str]]:
    try:
        with open(path) as f:
            ir = json.load(f)
    except json.JSONDecodeError as e:
        return False, [f"  json: {e}"]

    schema = load_schema()
    errors = validate_schema(ir, schema) + validate_semantics(ir)
    return len(errors) == 0, errors


def main():
    parser = argparse.ArgumentParser(description="Validate a PipeForge IR file")
    parser.add_argument("ir_file", help="Path to the IR JSON file")
    parser.add_argument("--quiet", action="store_true", help="Suppress output on success")
    args = parser.parse_args()

    ok, errors = validate_ir(args.ir_file)

    if ok:
        if not args.quiet:
            print(f"ok: {args.ir_file}")
        sys.exit(0)
    else:
        print(f"invalid: {args.ir_file}")
        for e in errors:
            print(e)
        sys.exit(1)


if __name__ == "__main__":
    main()
