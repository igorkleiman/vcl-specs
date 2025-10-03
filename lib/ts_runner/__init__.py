"""
ts_runner package
=================

Thin facade for the TS-as-code runner. Provides a stable, minimal public API for:
- Loading & validating YAML specs against the JSON Schema
- Executing HRV → (AT) → VCL logical plans on Spark
- Emitting column-level lineage events
- Running DQ gates and returning structured results

This module intentionally keeps imports lazy (to avoid pulling PySpark at import time).

Public API (re-exported):
    - load_spec(path: str, schema_path: str) -> dict
    - run_spec(spec_path: str, schema_path: str) -> None
    - emit_lineage(spec: dict, columns: list, input_tables: list, output_table: str, out_path: str = "lineage_events") -> None
    - register_macros(session) -> None
    - run_dq(df, rules) -> tuple[list, list]
"""

from __future__ import annotations

from importlib import import_module
from typing import Any, Dict, List, Tuple, Optional
import logging

__all__ = [
    "load_spec",
    "run_spec",
    "emit_lineage",
    "register_macros",
    "run_dq",
    "__version__",
    "get_logger",
]

# ---------------------------------------------------------------------------
# Versioning
# ---------------------------------------------------------------------------

__version__ = "0.1.0"

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

_logger: Optional[logging.Logger] = None


def get_logger(name: str = "ts_runner") -> logging.Logger:
    """Return a module-level logger with sane defaults (idempotent)."""
    global _logger
    if _logger is None:
        _logger = logging.getLogger(name)
        if not _logger.handlers:
            handler = logging.StreamHandler()
            fmt = "[%(asctime)s] %(levelname)s %(name)s - %(message)s"
            handler.setFormatter(logging.Formatter(fmt))
            _logger.addHandler(handler)
        _logger.setLevel(logging.INFO)
    return _logger


# ---------------------------------------------------------------------------
# Lazy imports to avoid PySpark cost at import time
# ---------------------------------------------------------------------------

def _mod(path: str):
    return import_module(path)


def load_spec(path: str, schema_path: str) -> Dict[str, Any]:
    """
    Parse and validate a TS YAML spec against the JSON schema.
    Delegates to lib.ts_runner.loader.load_spec.
    """
    return _mod("lib.ts_runner.loader").load_spec(path, schema_path)


def emit_lineage(
    spec: Dict[str, Any],
    columns: List[Dict[str, Any]],
    input_tables: List[str],
    output_table: str,
    out_path: str = "lineage_events",
) -> None:
    """
    Emit a column-level lineage event (OpenLineage-compatible JSON).
    Delegates to lib.ts_runner.lineage.emit_lineage.
    """
    return _mod("lib.ts_runner.lineage").emit_lineage(
        spec, columns, input_tables, output_table, out_path
    )


def register_macros(session) -> None:
    """
    Register UDFs/macros with a given SparkSession.
    Delegates to lib.ts_runner.macros.register.
    """
    return _mod("lib.ts_runner.macros").register(session)


def run_dq(df, rules) -> Tuple[List[tuple], List[tuple]]:
    """
    Run DQ checks and return (results, errors).
    Delegates to lib.ts_runner.dq.run_dq.
    """
    return _mod("lib.ts_runner.dq").run_dq(df, rules)


# ---------------------------------------------------------------------------
# Convenience runner
# ---------------------------------------------------------------------------

def run_spec(spec_path: str, schema_path: str) -> None:
    """
    End-to-end execution of a spec:
      1) Validate YAML
      2) Execute logical plan on Spark
      3) Apply DQ gates (fail on error-level)
      4) Publish VCL view
      5) Emit column-level lineage event

    This is a thin wrapper over lib.ts_runner.exec_spark.run
    so that callers can do:

        from lib.ts_runner import run_spec
        run_spec("models/foo/v1/spec.yaml", "yamlschema/ts_spec.schema.json")

    Raises:
        RuntimeError if DQ error rules fail or if execution fails.
    """
    log = get_logger()
    log.info("Running spec: %s", spec_path)
    return _mod("lib.ts_runner.exec_spark").run(spec_path, schema_path)
