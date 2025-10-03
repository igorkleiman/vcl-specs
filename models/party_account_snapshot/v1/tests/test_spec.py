# models/party_account_snapshot/v1/tests/test_spec.py
import pytest
from pyspark.sql import SparkSession
from chispa import assert_df_equality
from lib.ts_runner.loader import load_spec
from lib.ts_runner.exec_spark import run as run_spec

def test_transforms_match_golden(tmp_path):
    # Spark session fixture assumed
    spark = SparkSession.builder.getOrCreate()
    # Load golden input and register as HRV tables
    df_party = spark.read.parquet("models/.../tests/golden_input/party_core_sat.parquet")
    df_acct  = spark.read.parquet("models/.../tests/golden_input/account_core_sat.parquet")
    df_link  = spark.read.parquet("models/.../tests/golden_input/party_account_link.parquet")
    df_party.createOrReplaceTempView("edl.hrv_party.party_core_sat")     # or use CREATE TEMP VIEW AS SELECT
    df_acct.createOrReplaceTempView("edl.hrv_account.account_core_sat")
    df_link.createOrReplaceTempView("edl.hrv_relationship.party_account_link")

    # Execute spec and capture published view
    run_spec("models/party_account_snapshot/v1/spec.yaml", "yamlschema/ts_spec.schema.json")
    out_df = spark.table("edl.vcl.party_account_snapshot_v1")
    golden = spark.read.parquet("models/.../tests/golden_output/party_account_snapshot_v1.parquet")
    assert_df_equality(out_df, golden, ignore_row_order=True, ignore_nullable=True)
