#!/usr/bin/env python3
"""
ci/rules/validate_yaml_schema.py

Validate TS (Transformation Spec) YAML files against the JSON Schema.

Usage:
  # Validate all specs under models/ using yamlschema/ts_spec.schema.json
  python ci/rules/validate_yaml_schema.py models/ yamlschema/ts_spec.schema.json

  # Validate a single spec
  python ci/rules/validate_yaml_schema.py models/party_account_snapshot/v1/spec.yaml yamlschema/ts_spec.schema.json

  # Enforce extra rules (optional)
  python ci/rules/validate_yaml_schema.py models/ yamlschema/ts_spec.schema.json --require-doc-purpose

Exit codes:
  0  All specs valid
  1  Validation errors (schema or extra rules)
  2  Usage / IO / unexpected error


 - name: 'python:3.11'
  id: 'Validate YAML schema'
  entrypoint: bash
  args:['-lc', 'python ci/rules/validate_yaml_schema.py models/ yamlschema/ts_spec.schema.json  --require-doc-purpose]



"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path
from typing import List, Tuple, Dict, Any

import yaml
import json
from jsonschema import Draft7Validator, RefResolver, exceptions as js_exceptions

OK = 0
VALIDATION_ERROR = 1
RUNTIME_ERROR = 2


def load_json(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        raise RuntimeError(f"Failed to read JSON schema at {path}: {e}") from e


def load_yaml(path: Path) -> Dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("YAML root is not a mapping/object")
        return data
    except Exception as e:
        raise RuntimeError(f"Failed to parse YAML at {path}: {e}") from e


def find_specs(target: Path) -> List[Path]:
    if target.is_file():
        return [target]
    specs = []
    for p in target.rglob("spec.yaml"):
        specs.append(p)
    return sorted(specs)


def format_error(err: js_exceptions.ValidationError) -> str:
    # JSON Pointer-like path: e.g., model.version or columns[3].name
    if err.absolute_path:
        parts = []
        for seg in err.absolute_path:
            if isinstance(seg, int):
                parts.append(f"[{seg}]")
            else:
                if parts and parts[-1].endswith("]"):
                    # previous was an index; append with dot
                    parts.append(f".{seg}")
                else:
                    parts.append(seg if not parts else f".{seg}")
        path_str = "".join(parts)
    else:
        path_str = "<root>"

    cause = err.message
    return f"path={path_str} :: {cause}"


def extra_checks(spec: Dict[str, Any], require_doc_purpose: bool) -> List[str]:
    errors: List[str] = []
    if require_doc_purpose:
        purpose = (
            spec.get("doc", {}).get("purpose")
            if isinstance(spec.get("doc"), dict)
            else None
        )
        if not purpose or not str(purpose).strip():
            errors.append("doc.purpose is required (non-empty) when --require-doc-purpose is set")
    return errors


def validate_spec_file(spec_path: Path, schema: Dict[str, Any], require_doc_purpose: bool) -> Tuple[bool, List[str]]:
    errs: List[str] = []

    # Prepare validator (support $ref relative to schema file)
    base_uri = f"file://{spec_path.parent.as_posix()}/"
    resolver = RefResolver.from_schema(schema)  # handles internal refs
    validator = Draft7Validator(schema, resolver=resolver)

    try:
        spec = load_yaml(spec_path)
    except RuntimeError as e:
        return False, [str(e)]

    # Schema validation
    for err in sorted(validator.iter_errors(spec), key=lambda e: e.path):
        errs.append(format_error(err))

    # Extra rule checks
    errs.extend(extra_checks(spec, require_doc_purpose))

    return (len(errs) == 0), errs


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate TS spec YAML files against JSON Schema")
    ap.add_argument("target", help="Spec file or directory containing specs")
    ap.add_argument("schema", help="Path to ts_spec.schema.json")
    ap.add_argument("--require-doc-purpose", action="store_true",
                    help="Fail if doc.purpose is missing or empty")
    args = ap.parse_args()

    try:
        target = Path(args.target).resolve()
        schema_path = Path(args.schema).resolve()

        if not target.exists():
            print(f"[ERROR] Target not found: {target}", file=sys.stderr)
            return RUNTIME_ERROR
        if not schema_path.exists():
            print(f"[ERROR] Schema not found: {schema_path}", file=sys.stderr)
            return RUNTIME_ERROR

        schema = load_json(schema_path)
        spec_files = find_specs(target)
        if not spec_files:
            print(f"[WARN] No spec.yaml files found under {target}")
            return OK

        any_errors = False
        for spec in spec_files:
            ok, errs = validate_spec_file(spec, schema, args.require_doc_purpose)
            if ok:
                print(f"[OK] {spec}")
            else:
                any_errors = True
                print(f"[FAIL] {spec}")
                for e in errs:
                    print(f"  - {e}")

        return VALIDATION_ERROR if any_errors else OK

    except KeyboardInterrupt:
        print("\n[ERROR] Interrupted.", file=sys.stderr)
        return RUNTIME_ERROR
    except Exception as e:
        print(f"[ERROR] Unexpected error: {e}", file=sys.stderr)
        return RUNTIME_ERROR


if __name__ == "__main__":
    sys.exit(main())
