#!/usr/bin/env python3
"""
ci/rules/breaking_change.py

Detects breaking changes between the current TS spec and the previous version.
- If breaking changes are found and the current spec's MAJOR version has not increased,
  the script exits with non-zero status (failing CI).
- If no prior version is found, the script exits successfully (nothing to compare).

Usage:
  python ci/rules/breaking_change.py --spec models/party_account_snapshot/v1/spec.yaml
  python ci/rules/breaking_change.py --spec models/.../spec.yaml --prev-spec models/.../older/spec.yaml
  python ci/rules/breaking_change.py --spec models/.../spec.yaml --models-root models

Exit codes:
  0  OK
  1  Breaking changes detected but MAJOR version did NOT increase
  2  Spec parsing/IO error or invalid arguments

Cloud build step example:

- name: 'python:3.11'
  id: 'Breaking change detector'
  entrypoint: bash
  args: ['-lc', 'python ci/rules/breaking_change.py --spec models/party_account_snapshot/v1/spec.yaml']


"""


from __future__ import annotations
import argparse
import sys
from pathlib import Path
import re
import yaml
from typing import Dict, List, Tuple, Optional

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")

# ---------------------- Helpers ----------------------

def parse_semver(s: str) -> Tuple[int, int, int]:
    m = SEMVER_RE.match(s.strip())
    if not m:
        raise ValueError(f"Invalid semver: {s!r}")
    return tuple(int(x) for x in m.groups())  # type: ignore

def semver_lt(a: str, b: str) -> bool:
    return parse_semver(a) < parse_semver(b)

def is_dtype_narrowing(prev: str, curr: str) -> bool:
    """
    Heuristic for narrowing detection.
    - If types differ category (e.g., string -> int), treat as breaking (narrowing).
    - Numeric widths: decimal(p,s), int -> smaller bit width is narrowing.
    - Any unknown patterns: treat change as breaking conservatively.
    """
    p, c = prev.lower(), curr.lower()
    if p == c:
        return False

    # identical base type but different params
    # decimal(precision,scale)
    dec = re.compile(r"decimal\((\d+)\s*,\s*(\d+)\)")
    mp = dec.match(p)
    mc = dec.match(c)
    if mp and mc:
        pp, ps = int(mp.group(1)), int(mp.group(2))
        cp, cs = int(mc.group(1)), int(mc.group(2))
        # if precision decreased OR scale decreased in a way that loses info -> narrowing
        return (cp < pp) or (cs > ps)  # scale increase means fewer integer digits; conservative

    # integer widths
    ints = ["byte", "tinyint", "short", "smallint", "int", "integer", "bigint", "long"]
    if p in ints and c in ints:
        return ints.index(c) < ints.index(p)

    # float widths
    floats = ["float", "double"]
    if p in floats and c in floats:
        return floats.index(c) < floats.index(p)

    # string/variant to something else is narrowing
    if p in ["string", "varchar", "text", "variant", "json"] and c not in ["string", "varchar", "text", "variant", "json"]:
        return True

    # anything else changed => assume breaking/narrowing
    return True

def load_spec(path: Path) -> Dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a YAML mapping")
    # basic guards
    if "model" not in data or "version" not in data["model"] or "id" not in data["model"]:
        raise ValueError(f"{path} missing model.id/version")
    if "columns" not in data:
        data["columns"] = []
    if "publish" not in data:
        raise ValueError(f"{path} missing publish block")
    return data

def collect_columns(spec: Dict) -> Dict[str, Dict]:
    cols = {}
    for c in spec.get("columns", []):
        cols[c["name"]] = c
    return cols

def find_previous_spec(current_spec: Dict, current_path: Path, models_root: Path) -> Optional[Path]:
    """Scan all sibling version folders under the model and pick the highest < current version."""
    model_id = current_spec["model"]["id"]
    # model folder is models/<model_id>/
    # We scan for any spec.yaml below it
    model_dir = models_root / model_id
    if not model_dir.exists():
        # try to infer parent from current_path
        model_dir = current_path.parent.parent

    candidates: List[Tuple[str, Path]] = []
    for p in model_dir.rglob("spec.yaml"):
        try:
            s = load_spec(p)
            if s["model"]["id"] == model_id:
                ver = s["model"]["version"]
                if semver_lt(ver, current_spec["model"]["version"]):
                    candidates.append((ver, p))
        except Exception:
            continue

    if not candidates:
        return None

    # choose max version < current
    prev_path = sorted(candidates, key=lambda x: parse_semver(x[0]))[-1][1]
    return prev_path

# ---------------------- Core diff ----------------------

def diff_breaking(prev: Dict, curr: Dict) -> Dict[str, List[str]]:
    prev_cols = collect_columns(prev)
    curr_cols = collect_columns(curr)

    breaking: Dict[str, List[str]] = {
        "removed_columns": [],
        "renamed_columns": [],
        "narrowed_types": [],
        "materialization_change": [],
        "target_name_change": [],
    }

    # 1) removed columns
    for name in prev_cols:
        if name not in curr_cols:
            breaking["removed_columns"].append(name)

    # 2) renamed columns (heuristic: look for identical expr/dtype, diff name)
    prev_expr_to_names = {}
    for n, c in prev_cols.items():
        key = (c.get("expr"), (c.get("dtype") or "").lower())
        prev_expr_to_names.setdefault(key, []).append(n)
    for n, c in curr_cols.items():
        key = (c.get("expr"), (c.get("dtype") or "").lower())
        if key in prev_expr_to_names and n not in prev_expr_to_names[key]:
            # same expr/dtype existed but with a different name before
            old_names = ", ".join(prev_expr_to_names[key])
            breaking["renamed_columns"].append(f"{old_names} -> {n}")

    # 3) dtype narrowing
    for name, prev_c in prev_cols.items():
        if name in curr_cols:
            curr_c = curr_cols[name]
            pdt = (prev_c.get("dtype") or "").lower()
            cdt = (curr_c.get("dtype") or "").lower()
            if pdt and cdt and pdt != cdt and is_dtype_narrowing(pdt, cdt):
                breaking["narrowed_types"].append(f"{name}: {pdt} -> {cdt}")

    # 4) materialization change
    pv = prev.get("publish", {}).get("materialization")
    cv = curr.get("publish", {}).get("materialization")
    if pv and cv and pv != cv:
        breaking["materialization_change"].append(f"{pv} -> {cv}")

    # 5) target name change (catalog/schema/name tuple)
    def tgt_tuple(s: Dict) -> Tuple[str, str, str]:
        t = s.get("publish", {}).get("target", {}) or {}
        return (t.get("catalog", ""), t.get("schema", ""), t.get("name", ""))
    if tgt_tuple(prev) != tgt_tuple(curr):
        breaking["target_name_change"].append(f"{tgt_tuple(prev)} -> {tgt_tuple(curr)}")

    # prune empty categories
    breaking = {k: v for k, v in breaking.items() if v}
    return breaking

# ---------------------- Main ----------------------

def main():
    ap = argparse.ArgumentParser(description="Detect breaking changes in TS spec vs previous version")
    ap.add_argument("--spec", required=True, help="Path to current spec.yaml")
    ap.add_argument("--prev-spec", help="Path to previous spec.yaml (optional)")
    ap.add_argument("--models-root", default="models", help="Root folder where models live (for auto-discovery)")
    args = ap.parse_args()

    try:
        curr_path = Path(args.spec).resolve()
        curr = load_spec(curr_path)
    except Exception as e:
        print(f"[ERROR] Failed to load current spec: {e}", file=sys.stderr)
        return 2

    try:
        if args.prev_spec:
            prev_path = Path(args.prev_spec).resolve()
        else:
            prev_path = find_previous_spec(curr, curr_path, Path(args.models_root).resolve())
    except Exception as e:
        print(f"[ERROR] Failed to locate previous spec: {e}", file=sys.stderr)
        return 2

    if not prev_path or not prev_path.exists():
        print("[INFO] No previous spec found. Treating as initial version. ✅")
        return 0

    try:
        prev = load_spec(prev_path)
    except Exception as e:
        print(f"[ERROR] Failed to load previous spec: {e}", file=sys.stderr)
        return 2

    # diff
    breaking = diff_breaking(prev, curr)
    has_breaking = any(breaking.values())

    prev_ver = prev["model"]["version"]
    curr_ver = curr["model"]["version"]
    try:
        prev_major, _, _ = parse_semver(prev_ver)
        curr_major, _, _ = parse_semver(curr_ver)
    except Exception as e:
        print(f"[ERROR] Invalid semver: {e}", file=sys.stderr)
        return 2

    # report
    print(f"[INFO] Previous spec: {prev_path} (v{prev_ver})")
    print(f"[INFO] Current  spec: {curr_path} (v{curr_ver})")
    if not has_breaking:
        print("[OK] No breaking changes detected. ✅")
        return 0

    print("\n[WARN] Potential BREAKING changes detected:")
    for k, v in breaking.items():
        for item in v:
            print(f"  - {k}: {item}")

    if curr_major > prev_major:
        print("\n[OK] MAJOR version increased. Breaking changes are allowed. ✅")
        return 0
    else:
        print("\n[FAIL] Breaking changes detected but MAJOR version did NOT increase. ❌")
        print("       Please bump model.version MAJOR or revert breaking changes.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
