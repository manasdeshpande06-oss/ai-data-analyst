"""Safe deterministic SQL fast-path for clear single-table uploaded dataset queries.

Every SQL string returned by this module is subsequently validated by `pglast`
(`validate_sql`) and PostgreSQL `EXPLAIN` (`validate_sql_against_database`), and
executed exclusively on the `ai_analyst_readonly` connection with RLS active.
If a question contains filters, joins, dates, ambiguous columns, or unfamiliar
phrasing, this module returns None so Llama 3.2 handles SQL generation.
"""

from __future__ import annotations

import re
from typing import Any, Optional

NUMERIC_TYPES = {
    "smallint",
    "integer",
    "bigint",
    "decimal",
    "numeric",
    "real",
    "double precision",
}

DISQUALIFYING_PHRASES = (
    " where ",
    " except ",
    " without ",
    " excluding ",
    " between ",
    " greater than ",
    " more than ",
    " less than ",
    " fewer than ",
    " above ",
    " below ",
    " over ",
    " under ",
    " since ",
    " before ",
    " after ",
    " compared to ",
    " ratio ",
    " percentage ",
    " percent ",
    " growth ",
    " trend ",
    " by month ",
    " per month ",
    " each month ",
    " over time ",
    " by year ",
    " quarterly ",
    " vs ",
    " versus ",
)


def _normalize_text(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_]+", " ", (text or "").lower()).strip()
    return f" {cleaned} "


def _quote_ident(ident: str) -> str:
    return '"' + str(ident).replace('"', '""') + '"'


def _table_ref(table_name: str, schema_name: str = "uploaded") -> str:
    return f"{_quote_ident(schema_name)}.{_quote_ident(table_name)}"


def _col_tokens(col_name: str) -> list[str]:
    return [t for t in col_name.lower().split("_") if t]


def _score_column_match(q_norm: str, col_name: str) -> int:
    col_lower = col_name.lower()
    readable = col_lower.replace("_", " ")
    if f" {readable} " in q_norm or f" {col_lower} " in q_norm:
        return 100 + len(readable)

    tokens = _col_tokens(col_lower)
    if not tokens:
        return 0
    matched = sum(1 for tok in tokens if len(tok) >= 3 and f" {tok} " in q_norm)
    if matched == len(tokens):
        return 70 + matched * 5
    if matched >= 1 and len(tokens) <= 3:
        # Handle slight abbreviations like "salary" matching "monthly_salary_inr"
        significant = [t for t in tokens if len(t) >= 4]
        if any(f" {tok} " in q_norm for tok in significant):
            return 45 + matched * 5
    if " salary " in q_norm or " paid " in q_norm or " pay " in q_norm:
        if "salary" in tokens or "compensation" in tokens or "wage" in tokens or "ctc" in tokens:
            return 55
    return 0


def _match_unique_column(q_norm: str, candidate_cols: list[str]) -> Optional[str]:
    scored = [
        (col, _score_column_match(q_norm, col))
        for col in candidate_cols
    ]
    scored = [(col, score) for col, score in scored if score > 0]
    if not scored:
        return None
    scored.sort(key=lambda item: item[1], reverse=True)
    if len(scored) > 1 and scored[0][1] == scored[1][1]:
        return None
    return scored[0][0]


def _extract_agg(q_norm: str) -> Optional[str]:
    if any(k in q_norm for k in (" average ", " avg ", " mean ")):
        return "AVG"
    if any(k in q_norm for k in (" total ", " sum ")):
        return "SUM"
    if any(k in q_norm for k in (" minimum ", " min ")):
        return "MIN"
    if any(k in q_norm for k in (" maximum ", " max ")):
        return "MAX"
    return None


def _has_disqualifiers(q_norm: str) -> bool:
    if any(phrase in q_norm for phrase in DISQUALIFYING_PHRASES):
        return True
    # Numbers outside "top N" / "bottom N" often indicate WHERE filters
    without_top = re.sub(r"\b(top|bottom|first|last|highest|lowest)\s+\d+\b", "", q_norm)
    if re.search(r"\b\d+\b", without_top):
        return True
    if " and " in q_norm:
        return True
    return False


def try_generate_uploaded_sql_fast(
    question: str,
    retrieved_schema: dict[str, Any],
) -> Optional[str]:
    """
    Attempt deterministic PostgreSQL SQL generation for unambiguous single-table
    uploaded CSV questions. Returns None if Llama 3.2 should handle it instead.
    """
    if not retrieved_schema or len(retrieved_schema) != 1:
        return None

    table_name, table_info = next(iter(retrieved_schema.items()))
    schema_name = str(table_info.get("schema") or "uploaded")
    if schema_name != "uploaded" and not table_name.startswith("uploaded_"):
        return None

    columns = table_info.get("columns", [])
    if not columns:
        return None

    q_norm = _normalize_text(question)
    if _has_disqualifiers(q_norm):
        return None

    numeric_cols = [c["name"] for c in columns if c.get("type") in NUMERIC_TYPES]
    text_cols = [c["name"] for c in columns if c.get("type") not in NUMERIC_TYPES]
    all_cols = [c["name"] for c in columns]
    fq_table = _table_ref(table_name, schema_name=schema_name)

    # 1. Top/Bottom N records query: e.g. "Show the top 5 highest-paid employees"
    top_match = re.search(r"\b(?:top|bottom|first|last)\s+(\d+)\b", q_norm)
    if top_match and any(k in q_norm for k in (" show ", " list ", " give ", " find ", " display ", " who are ", " what are ")):
        limit_n = int(top_match.group(1))
        if 1 <= limit_n <= 100:
            metric_col = _match_unique_column(q_norm, numeric_cols)
            if metric_col:
                order_dir = "ASC" if any(k in q_norm for k in (" bottom ", " lowest ", " least ", " smallest ", " cheapest ")) else "DESC"
                select_cols = ", ".join(_quote_ident(c) for c in all_cols[:8])
                return (
                    f"SELECT {select_cols}\n"
                    f"FROM {fq_table}\n"
                    f"ORDER BY {_quote_ident(metric_col)} {order_dir} NULLS LAST\n"
                    f"LIMIT {limit_n};"
                )

    # 2. Grouped count: "How many ... in/by/per each <group_col>?"
    if any(k in q_norm for k in (" how many ", " count ")) and any(
        k in q_norm for k in (" each ", " per ", " by ", " in each ")
    ):
        group_col = _match_unique_column(q_norm, text_cols or all_cols)
        if group_col:
            gq = _quote_ident(group_col)
            return (
                f"SELECT {gq}, COUNT(*) AS record_count\n"
                f"FROM {fq_table}\n"
                f"GROUP BY {gq}\n"
                f"ORDER BY record_count DESC;"
            )

    # 3. Total record count: "How many rows/records/employees are there?"
    if re.search(r"\b(how many|total number of|count of)\b", q_norm) and not any(
        k in q_norm for k in (" each ", " per ", " by ")
    ):
        matched_num = _match_unique_column(q_norm, numeric_cols)
        if matched_num is None:
            return f"SELECT COUNT(*) AS total_count FROM {fq_table};"

    # 4. Which <group_col> has the highest/lowest <agg> <metric_col>?
    if " which " in q_norm and any(
        k in q_norm for k in (" highest ", " largest ", " most ", " biggest ", " top ", " lowest ", " smallest ", " least ")
    ):
        group_col = _match_unique_column(q_norm, text_cols)
        metric_col = _match_unique_column(q_norm, numeric_cols)
        agg = _extract_agg(q_norm)
        if not agg and " most " in q_norm and metric_col is None:
            if group_col:
                gq = _quote_ident(group_col)
                return (
                    f"SELECT {gq}, COUNT(*) AS record_count\n"
                    f"FROM {fq_table}\n"
                    f"GROUP BY {gq}\n"
                    f"ORDER BY record_count DESC\n"
                    f"LIMIT 1;"
                )
        if group_col and metric_col:
            sql_agg = agg or "SUM"
            alias_prefix = {
                "AVG": "average",
                "SUM": "total",
                "MIN": "min",
                "MAX": "max",
            }[sql_agg]
            alias = _quote_ident(f"{alias_prefix}_{metric_col}"[:63])
            order_dir = "ASC" if any(k in q_norm for k in (" lowest ", " smallest ", " least ")) else "DESC"
            gq = _quote_ident(group_col)
            mq = _quote_ident(metric_col)
            return (
                f"SELECT {gq}, {sql_agg}({mq}) AS {alias}\n"
                f"FROM {fq_table}\n"
                f"GROUP BY {gq}\n"
                f"ORDER BY {alias} {order_dir} NULLS LAST\n"
                f"LIMIT 1;"
            )

    # 5. Grouped breakdown by dimension: "<agg> <metric> by/per/for each <group_col>"
    if any(k in q_norm for k in (" by ", " per ", " each ")):
        agg = _extract_agg(q_norm)
        group_col = _match_unique_column(q_norm, text_cols)
        metric_col = _match_unique_column(q_norm, numeric_cols)
        if agg and group_col and metric_col:
            alias_prefix = {
                "AVG": "average",
                "SUM": "total",
                "MIN": "min",
                "MAX": "max",
            }[agg]
            alias = _quote_ident(f"{alias_prefix}_{metric_col}"[:63])
            gq = _quote_ident(group_col)
            mq = _quote_ident(metric_col)
            return (
                f"SELECT {gq}, {agg}({mq}) AS {alias}\n"
                f"FROM {fq_table}\n"
                f"GROUP BY {gq}\n"
                f"ORDER BY {alias} DESC NULLS LAST;"
            )

    # 6. Single overall aggregate: "What is the average/total/min/max <metric_col>?"
    agg = _extract_agg(q_norm)
    if not agg:
        if any(k in q_norm for k in (" highest ", " maximum ")):
            agg = "MAX"
        elif any(k in q_norm for k in (" lowest ", " minimum ")):
            agg = "MIN"
    if agg and not any(k in q_norm for k in (" each ", " per ", " by ", " which ")):
        metric_col = _match_unique_column(q_norm, numeric_cols)
        group_col = _match_unique_column(q_norm, text_cols)
        if metric_col and group_col is None:
            alias_prefix = {
                "AVG": "average",
                "SUM": "total",
                "MIN": "min",
                "MAX": "max",
            }[agg]
            alias = _quote_ident(f"{alias_prefix}_{metric_col}"[:63])
            return f"SELECT {agg}({_quote_ident(metric_col)}) AS {alias} FROM {fq_table};"

    return None
