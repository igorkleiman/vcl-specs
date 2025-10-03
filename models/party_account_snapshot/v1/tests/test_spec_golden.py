from __future__ import annotations
import os
import tempfile
from pathlib import Path
import yaml
from chispa import assert_df_equality
from pyspark.sql import functions as F
from lib.ts_runner import run_spec
from conftest import write_single_parquet, read_parquet_any

HERE = Path(__file__).resolve().parent
MODEL_DIR = HERE.parent
ORIG_SPEC_PATH = MODEL_DIR / "spec.yaml"
SCHEMA_PATH = Path("yamlschema/ts_spec.schema.json")

# Golden I/O
GIN = HERE / "golden_input"
GOUT_DIR = HERE / "golden_output"
GOUT = GOUT_DIR / "party_account_snapshot_v1.parquet"

# Map input parquet -> temp view name
INPUT_MAP = {
    "party_core_sat.parquet": "party_core_sat",
    "account_core_sat.parquet": "account_core_sat",
    "party_account_link.parquet": "party_account_link",
}

def _register_inputs_as_global_temp_views(spark):
    for fname, view_name in INPUT_MAP.items():
        p = GIN / fname
        if not p.exists():
            raise FileNotFoundError(f"Missing golden input: {p}")
        # Use resilient reader (works with both Spark dir and single-file parquet)
        df = read_parquet_any(spark, p)
        df.createOrReplaceGlobalTempView(view_name)  # global_temp.<view_name>

def _expose_global_temp_under_db(spark, db: str = "edl_hrv_schema"):
    spark.sql(f"CREATE DATABASE IF NOT EXISTS `{db}`")
    for view_name in INPUT_MAP.values():
        spark.sql(
            f"CREATE OR REPLACE VIEW `{db}`.`{view_name}` AS "
            f"SELECT * FROM global_temp.`{view_name}`"
        )

def _patched_spec_path_for_global_temp() -> Path:
    spec = yaml.safe_load(ORIG_SPEC_PATH.read_text(encoding="utf-8"))

    # Inputs → read from global_temp (2-part only)
    for inp in spec.get("inputs", []):
        table = inp["table"]
        inp.pop("catalog", None)
        inp["schema"] = "global_temp"
        inp["table"] = table

    # Publish → safe in tests
    if "publish" in spec and "target" in spec["publish"]:
        spec["publish"]["target"].pop("catalog", None)
        spec["publish"]["target"]["schema"] = "default"

    tmp = Path(tempfile.mkstemp(prefix="patched_spec_", suffix=".yaml")[1])
    tmp.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    return tmp

def _select_stable_columns(df):
    cols = [
        "party_lei",
        "party_res_country",
        "account_iban",
        "currency",
        "avg_daily_amount_30d",
        # Drop time-variant fields to avoid flakes:
        # "asof_business_date",
        # "asof_system_ts",
    ]
    existing = [c for c in cols if c in df.columns]
    return df.select(*existing)

def test_spec_against_golden(spark):
    # 1) Register inputs as global_temp.<name>
    _register_inputs_as_global_temp_views(spark)

    # 2) Patch spec to point to global_temp
    patched_spec = _patched_spec_path_for_global_temp()

    # 3) Run the spec end-to-end
    run_spec(str(patched_spec), str(SCHEMA_PATH))

    # 4) Grab produced frame (runner exposes a temp view 'to_publish' before publish)
    out_df = spark.table("to_publish")
    out_df = _select_stable_columns(out_df)

    # 5) UPDATE_GOLDEN mode to regenerate expected output
    if os.environ.get("UPDATE_GOLDEN", "0") in ("1", "true", "True"):
        write_single_parquet(out_df, GOUT)
        # sanity read-back (resilient)
        reloaded = read_parquet_any(spark, GOUT)
        assert reloaded.count() == out_df.count()
        return

    # 6) Compare with expected parquet (resilient reader)
    if not GOUT.exists():
        raise FileNotFoundError(
            f"Golden output missing: {GOUT}.\nRun with UPDATE_GOLDEN=1 to generate it."
        )
    exp_df = read_parquet_any(spark, GOUT)
    exp_df = _select_stable_columns(exp_df)

    assert_df_equality(out_df, exp_df, ignore_row_order=True, ignore_nullable=True)
