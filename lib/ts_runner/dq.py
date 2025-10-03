import re

# --- lightweight macro scrubber (no Python UDFs) ---
_MACRO_REPLACEMENTS = [
    (re.compile(r"\bmacros\.asof_business_date\s*\(\s*\)", re.IGNORECASE), "current_date()"),
    (re.compile(r"\bmacros\.asof_system_ts\s*\(\s*\)",      re.IGNORECASE), "current_timestamp()"),
    (re.compile(r"\bmacros\.mavg_amount\s*\([^)]*\)",       re.IGNORECASE), "CAST(0.0 AS DOUBLE)"),
    (re.compile(r"\bmavg_amount\s*\([^)]*\)",               re.IGNORECASE), "CAST(0.0 AS DOUBLE)"),
    (re.compile(r"\bmacros\.",                              re.IGNORECASE), ""),
]

def _apply_macros(expr: str) -> str:
    out = expr.strip()
    for pat, repl in _MACRO_REPLACEMENTS:
        out = pat.sub(repl, out)
    return out

# For JOIN-level rules (where r./p./a. are in scope) we also help with bare is_current + a few common unqualified fields.
def _normalize_for_join(expr: str) -> str:
    out = _apply_macros(expr)

    # Expand bare is_current -> r & p & a
    def _expand_is_current(m):
        tail = m.group(1) or ""
        return "(r.is_current AND p.is_current AND a.is_current)" + tail
    out = re.sub(r'(?<![\w.])is_current(?![\w.])(\s*=\s*true)?', _expand_is_current, out, flags=re.IGNORECASE)

    # Nudge a few commonly unqualified columns to their owners
    out = re.sub(r'(?<![\w.])account_status(?![\w.])', "a.account_status", out, flags=re.IGNORECASE)
    out = re.sub(r'(?<![\w.])iban(?![\w.])',            "a.iban",          out, flags=re.IGNORECASE)
    out = re.sub(r'(?<![\w.])ccy(?![\w.])',             "a.ccy",           out, flags=re.IGNORECASE)
    out = re.sub(r'(?<![\w.])lei(?![\w.])',             "p.lei",           out, flags=re.IGNORECASE)
    out = re.sub(r'(?<![\w.])country_code(?![\w.])',    "p.country_code",  out, flags=re.IGNORECASE)
    return out

# Projected-DF rules should reference final column names; only scrub macros.
def _normalize_for_projected(expr: str) -> str:
    return _apply_macros(expr)

def _has_source_qualifiers(sql: str) -> bool:
    # if the rule references r./p./a., we must evaluate it on the join chain
    return bool(re.search(r'(?<!\w)(?:r|p|a)\.', sql))

def _join_chain_sql(joins: list[dict]) -> str:
    parts = []
    for i, j in enumerate(joins):
        jtype = j["type"].upper()
        left  = j["left"].strip()
        right = j["right"].strip()
        cond  = j["condition"].strip()
        if i == 0:
            parts.append(f"{left} {jtype} JOIN {right} ON {cond}")
        else:
            parts.append(f"{jtype} JOIN {right} ON {cond}")
    return " ".join(parts)

def _filters_sql(filters) -> str:
    if not filters:
        return ""
    clauses = [f"({_normalize_for_join(f)})" for f in filters]
    return " WHERE " + " AND ".join(clauses)

def run_dq(spark, df, joins, filters, dq_rules):
    """
    Evaluate DQ rules:
      - rules with r./p./a. => run on the JOIN chain (aliases in scope)
      - rules without those qualifiers => run on the *projected* df (final column names like party_lei)
    Returns (results, error_names)
    """
    results, errors = [], []

    # Pre-build join+filters for qualified rules
    base_from = _join_chain_sql(joins)
    base_where = _filters_sql(filters)  # already normalized for join-level

    for r in (dq_rules or []):
        raw = (r.get("condition") or "").strip()
        name = r.get("id") or r.get("name") or "<unnamed>"
        level = (r.get("level") or "error").lower()

        if _has_source_qualifiers(raw):
            cond_sql = _normalize_for_join(raw)
            suffix = (" WHERE " if base_where == "" else " AND ") + f"NOT ({cond_sql})"
            sql = f"SELECT 1 FROM {base_from}{base_where}{suffix} LIMIT 1"
            failed = len(spark.sql(sql).take(1)) > 0
        else:
            cond_sql = _normalize_for_projected(raw)
            failed = df.filter(f"NOT ({cond_sql})").limit(1).count() > 0

        results.append({"name": name, "failed": failed, "level": level})
        if failed and level == "error":
            errors.append(name)

    return results, errors
