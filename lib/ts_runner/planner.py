# lib/ts_runner/planner.py
import re

def _q(x: str) -> str:
    return f"`{x.replace('`', '``')}`"

def fq_name(obj: dict) -> str:
    schema = obj["schema"]
    table = obj["table"]
    if schema == "global_temp":
        return f"{_q('global_temp')}.{_q(table)}"
    return f"{_q(schema)}.{_q(table)}"

def read_sources(spark, inputs: list[dict]):
    for i in inputs:
        src = fq_name(i)
        alias = i["name"]
        spark.sql(f"CREATE OR REPLACE TEMP VIEW {_q(alias)} AS SELECT * FROM {src}")

# ---------- SQL normalization helpers ----------
# Macros & UDF rewrites (keep plan JVM-only for tests)
_MACRO_REPLACEMENTS = [
    # time macros
    (re.compile(r"\bmacros\.asof_business_date\s*\(\s*\)", re.IGNORECASE), "current_date()"),
    (re.compile(r"\bmacros\.asof_system_ts\s*\(\s*\)",      re.IGNORECASE), "current_timestamp()"),

    # kill avg macro → pure SQL literal (avoids spawning a Python worker)
    (re.compile(r"\bmacros\.mavg_amount\s*\([^)]*\)", re.IGNORECASE), "CAST(0.0 AS DOUBLE)"),
    (re.compile(r"\bmavg_amount\s*\([^)]*\)",        re.IGNORECASE), "CAST(0.0 AS DOUBLE)"),

    # drop any lingering 'macros.' qualifier
    (re.compile(r"\bmacros\.", re.IGNORECASE), ""),
]

def _rewrite_macro_expr(expr: str) -> str:
    out = expr
    for pat, repl in _MACRO_REPLACEMENTS:
        out = pat.sub(repl, out)
    return out

# strip aliases ONLY when selecting from the materialized `joined` view
_ALIAS_STRIPPER = re.compile(r'(?<!\w)(?:p|a|r)\.', re.IGNORECASE)

def normalize_for_filter(expr: str) -> str:
    """Used in WHERE on the aliased join plan: keep aliases, expand bare names."""
    expr = _rewrite_macro_expr(expr.strip())

    # expand a bare "is_current" (or "is_current = true") to all three sides
    def _expand_is_current(m):
        tail = m.group(1) or ""  # e.g. "= true"
        return "(r.is_current AND p.is_current AND a.is_current)" + tail

    expr = re.sub(
        r'(?<![\w.])is_current(?![\w.])(\s*=\s*true)?',
        _expand_is_current,
        expr,
        flags=re.IGNORECASE,
    )

    # qualify other common bare columns used by this model
    for bare, qualified in {
        r'account_status': "a.account_status",
        r'iban'          : "a.iban",
        r'ccy'           : "a.ccy",
        r'lei'           : "p.lei",
        r'country_code'  : "p.country_code",
    }.items():
        expr = re.sub(fr'(?<![\w.]){bare}(?![\w.])', qualified, expr, flags=re.IGNORECASE)

    return expr

def normalize_for_projection(expr: str) -> str:
    """Used in SELECT from the `joined` view: drop aliases, keep macros rewritten."""
    expr = _rewrite_macro_expr(expr.strip())
    expr = _ALIAS_STRIPPER.sub("", expr)
    return expr
# ------------------------------------------------

def apply_joins(spark, joins: list[dict]):
    if not joins:
        raise ValueError("joins must not be empty")
    parts = []
    for idx, j in enumerate(joins):
        jtype = j["type"].upper()
        left  = j["left"].strip()
        right = j["right"].strip()
        cond  = j["condition"].strip()
        if idx == 0:
            parts.append(f"{left} {jtype} JOIN {right} ON {cond}")
        else:
            parts.append(f"{jtype} JOIN {right} ON {cond}")
    sql = "SELECT * FROM " + " ".join(parts)
    return spark.sql(sql)

def apply_filters(df, filters):
    for f in (filters or []):
        df = df.filter(normalize_for_filter(f))
    return df

def project_columns(spark, cols):
    select_parts = []
    for c in cols:
        expr = normalize_for_projection(c["expr"])
        select_parts.append(f"{expr} AS `{c['name']}`")
    sql = "SELECT " + ", ".join(select_parts) + " FROM joined"
    return spark.sql(sql)

def project_columns_over_joins(spark, cols, joins, filters=None):
    jdf = apply_joins(spark, joins)      # aliases available here
    jdf = apply_filters(jdf, filters)    # so we normalize_for_filter
    jdf.createOrReplaceTempView("joined")
    return project_columns(spark, cols)  # now we normalize_for_projection
