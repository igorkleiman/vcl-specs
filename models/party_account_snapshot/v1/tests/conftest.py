# models/party_account_snapshot/v1/tests/conftest.py
import os, sys, tempfile, shutil
from pathlib import Path
import pytest
from pyspark.sql import SparkSession, DataFrame
from typing import Union

def _is_win_hadoop_error(exc: Exception) -> bool:
    msg = str(exc)
    return any(s in msg for s in (
        "HADOOP_HOME",
        "hadoop.home.dir",
        "winutils",
        "NativeIO$Windows.access0",
        "Hadoop bin directory does not exist",
    ))

@pytest.fixture(scope="session")
def spark():
    # Ensure Spark uses this venv’s Python for driver + workers
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

    wh = Path(tempfile.gettempdir()) / "spark-warehouse"
    wh.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.gettempdir()) / "spark-tmp"
    tmp.mkdir(parents=True, exist_ok=True)

    # Do NOT set HADOOP_HOME here; leaving it unset keeps Spark away from winutils.
    spark = (
        SparkSession.builder
        .master("local[*]")
        .appName("vcl-specs-golden-local")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.warehouse.dir", f"file:///{wh.as_posix()}")
        .config("spark.hadoop.hadoop.tmp.dir", str(tmp))
        .config("spark.pyspark.python", sys.executable)
        .config("spark.pyspark.driver.python", sys.executable)
        .config("spark.sql.execution.arrow.pyspark.enabled", "true")
        .getOrCreate()
    )
    yield spark
    spark.stop()

def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

def _clean_path(path: Path) -> None:
    if path.exists():
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()

def _pandas_write_parquet(df: DataFrame, path: Path) -> None:
    """Write a single parquet file via Pandas/pyarrow (driver-only; no Hadoop)."""
    import pandas as pd  # requires pandas + pyarrow installed
    _ensure_parent(path)
    pdf = df.toPandas()  # Arrow fast-path on driver
    pdf.to_parquet(str(path), index=False)

def write_single_parquet(df: DataFrame, path: Path):
    """
    Golden writer: on Windows, always use Pandas/pyarrow to avoid winutils.
    Else try Spark writer and fall back if Hadoop native errors appear.
    """
    path = Path(path)
    _clean_path(path)

    if os.name == "nt":
        _pandas_write_parquet(df, path)
        return

    try:
        df.coalesce(1).write.mode("overwrite").parquet(str(path))
    except Exception as e:
        if _is_win_hadoop_error(e):
            _pandas_write_parquet(df, path)
        else:
            raise

def read_parquet_any(spark: SparkSession, path: Union[Path, str]) -> DataFrame:
    """
    Read parquet with Spark; on Windows/Hadoop native issues, fall back to
    Pandas/pyarrow -> Spark (driver-only).
    """
    p = str(path)
    try:
        return spark.read.parquet(p)
    except Exception as e:
        if os.name == "nt" and _is_win_hadoop_error(e):
            import pandas as pd
            pdf = pd.read_parquet(p)
            return spark.createDataFrame(pdf)
        raise
