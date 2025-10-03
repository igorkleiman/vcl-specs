# lib/ts_runner/exec_spark.py
import os
import sys
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.errors.exceptions.captured import AnalysisException

from lib.ts_runner.loader import load_spec
from lib.ts_runner import macros
from lib.ts_runner.planner import read_sources, project_columns_over_joins
from lib.ts_runner.dq import run_dq
from lib.ts_runner.lineage import emit_lineage


def _q(x: str) -> str:
    return f"`{x.replace('`', '``')}`"


def run(spec_path, schema_path):
    # Make Spark workers use THIS Python (set before creating the session)
    py = sys.executable
    os.environ["PYSPARK_PYTHON"] = py
    os.environ["PYSPARK_DRIVER_PYTHON"] = py

    spark = SparkSession.builder.appName("ts_runner").getOrCreate()
    spec = load_spec(spec_path, schema_path)

    # UDFs/macros (fine even if planner rewrites macros → pure SQL)
    macros.register(spark)

    # Inputs → temp views expected by joins
    read_sources(spark, spec["inputs"])

    # Build: JOIN → FILTER → PROJECT (planner handles normalization/qualification)
    df = project_columns_over_joins(
        spark,
        cols=spec["columns"],
        joins=spec["joins"],
        filters=spec.get("filters"),
    )

    # Run DQ against the projected DF (so named columns exist)
    dq_results, dq_errors = run_dq(
        spark=spark,
        df=df,
        joins=spec["joins"],
        filters=spec.get("filters"),
        dq_rules=spec.get("dq_rules"),
    )
    if dq_errors:
        raise RuntimeError(f"DQ failed (error-level): {dq_errors}")

    # Column masks (post-DQ)
    for col, mask in (spec.get("policies", {}).get("column_masks", {}) or {}).items():
        if col in df.columns:
            df = df.withColumn(col, F.expr(f"{mask}({col})"))

    # Expose the DF for tests under a stable name and KEEP IT
    df.createOrReplaceTempView("to_publish")

    # Try to publish as a persistent view; if Spark blocks (temp ref), fall back to temp
    tgt = spec["publish"]["target"]
    schema, name = tgt["schema"], tgt["name"]
    full_name = f"{_q(schema)}.{_q(name)}"

    # Use a separate staging name for the CREATE VIEW attempt
    df.createOrReplaceTempView("__to_publish__")
    try:
        spark.sql(f"CREATE OR REPLACE VIEW {full_name} AS SELECT * FROM __to_publish__")
    except AnalysisException as ae:
        errcls = getattr(ae, "errorClass", None) or ""
        if "INVALID_TEMP_OBJ_REFERENCE" in str(ae) or errcls == "INVALID_TEMP_OBJ_REFERENCE":
            # Fall back: create a TEMP view with the target name (session-scoped)
            spark.sql(f"CREATE OR REPLACE TEMP VIEW {_q(name)} AS SELECT * FROM to_publish")
        else:
            raise
    finally:
        # Clean up the staging view; DO NOT drop 'to_publish'
        # Try both persistent and temp variants so it works on all Spark versions.
        try:
            spark.sql("DROP VIEW IF EXISTS __to_publish__")
        except Exception:
            pass
        try:
            spark.sql("DROP TEMP VIEW IF EXISTS __to_publish__")
        except Exception:
            pass


    # Lineage (referencing the intended full target name is fine even if temp)
    input_tbls = [f"{_q(i['schema'])}.{_q(i['table'])}" for i in spec["inputs"]]
    emit_lineage(spec, spec["columns"], input_tbls, full_name)

    return df, dq_results


if __name__ == "__main__":
    run(sys.argv[1], "yamlschema/ts_spec.schema.json")
