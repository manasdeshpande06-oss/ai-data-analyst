from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime
from decimal import Decimal
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg2 import sql as pg_sql

from app.auth import get_current_user
from app.datasets_store import (
    list_user_datasets,
    resolve_authorized_dataset,
    user_context_from_user,
)
from app.insight_generator import generate_insights
from app.result_analyzer import calculate_result_facts
from app.schema_inspector import get_connection, inspect_database
from app.sql_executor import _apply_rls_context, execute_sql

router = APIRouter()
_rls_user_ctx: ContextVar[Optional[dict]] = ContextVar("dashboard_rls_user_ctx", default=None)


@contextmanager
def _rls_context_scope(user_context):
    token = _rls_user_ctx.set(user_context)
    try:
        yield
    finally:
        _rls_user_ctx.reset(token)

NUMERIC_PG_TYPES = {
    "smallint",
    "integer",
    "bigint",
    "decimal",
    "numeric",
    "real",
    "double precision",
}

DATE_PG_TYPES = {
    "date",
    "timestamp without time zone",
    "timestamp with time zone",
}


def _to_json_value(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def run_dashboard_query(sql, user_context=None):
    ctx = user_context if user_context is not None else _rls_user_ctx.get()
    result = execute_sql(sql, user_context=ctx)

    if "error" in result:
        raise HTTPException(status_code=500, detail=result["error"])

    columns = result["columns"]
    rows = result["rows"]

    data = []

    for row in rows:
        item = {}
        for column, value in zip(columns, row):
            item[column] = _to_json_value(value)
        data.append(item)

    return data


def _run_readonly_sql(query_composable, user_context=None):
    """Execute a psycopg2 sql.Composable query using the read-only role with RLS context."""
    ctx = user_context if user_context is not None else _rls_user_ctx.get()
    connection = None
    try:
        connection = get_connection()
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL search_path TO public, uploaded")
            cursor.execute("SET LOCAL statement_timeout = '10s'")
            _apply_rls_context(cursor, ctx)
            cursor.execute(query_composable)
            columns = [desc[0] for desc in cursor.description] if cursor.description else []
            rows = cursor.fetchmany(1000)
        return columns, [[_to_json_value(v) for v in row] for row in rows]
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Failed to query dashboard dataset.",
        ) from exc
    finally:
        if connection:
            connection.close()


def _is_uploaded(table_name, info):
    return table_name.startswith("uploaded_") or info.get("schema") == "uploaded"


def _humanize(name):
    return name.replace("_", " ").strip().title()


def _strip_upload_prefix(table_name):
    stripped = re.sub(r"^uploaded_u_[0-9a-f]{8}_", "", table_name)
    if stripped != table_name:
        return stripped
    if table_name.startswith("uploaded_"):
        return table_name[len("uploaded_"):]
    return table_name


def _is_id_column(col_name):
    lower = col_name.lower()
    return (
        lower == "id"
        or lower.endswith("_id")
        or lower.endswith("_no")
        or lower.endswith("_code")
    )


def _validate_dataset_selection(current_user: dict, dataset: Optional[str]):
    """Validate and resolve the requested dataset strictly for current_user."""
    record = resolve_authorized_dataset(current_user, dataset, allow_none=False)
    schema = inspect_database()
    if record["dataset_type"] == "demo":
        return "ecommerce", None, schema, record

    phys = record["physical_table_name"]
    if phys not in schema or not _is_uploaded(phys, schema[phys]):
        raise HTTPException(
            status_code=404,
            detail="Uploaded dataset table was not found.",
        )

    return phys, schema[phys], schema, record


def _analyze_uploaded_columns(table_name, info):
    """Classify numeric, measure, date, and categorical columns dynamically with RLS row count."""
    columns = info.get("columns", [])
    table_ident = pg_sql.Identifier("uploaded", table_name)
    _, count_rows = _run_readonly_sql(pg_sql.SQL("SELECT COUNT(*) FROM {}").format(table_ident))
    row_count = int(count_rows[0][0] or 0) if count_rows else int(info.get("row_count", 0) or 0)

    numeric_cols = [c["name"] for c in columns if c["type"] in NUMERIC_PG_TYPES]
    measure_cols = [c for c in numeric_cols if not _is_id_column(c)] or numeric_cols
    date_cols = [c["name"] for c in columns if c["type"] in DATE_PG_TYPES]
    text_cols = [
        c["name"]
        for c in columns
        if c["type"] not in NUMERIC_PG_TYPES and c["type"] not in DATE_PG_TYPES
    ]
    non_id_text_cols = [c for c in text_cols if not _is_id_column(c)]

    distinct_counts = {}
    if row_count > 0:
        for col in (non_id_text_cols or text_cols)[:8]:
            q = pg_sql.SQL("SELECT COUNT(DISTINCT {}) FROM {}").format(
                pg_sql.Identifier(col),
                table_ident,
            )
            _, rows = _run_readonly_sql(q)
            distinct_counts[col] = int(rows[0][0] or 0) if rows else 0

    group_cols = [
        c for c in non_id_text_cols
        if 2 <= distinct_counts.get(c, 0) < row_count
        and distinct_counts.get(c, 0) <= 25
        and (row_count <= 4 or distinct_counts.get(c, 0) <= max(2, int(row_count * 0.75)))
    ]
    if not group_cols:
        group_cols = [
            c for c in non_id_text_cols
            if 1 <= distinct_counts.get(c, 0) < row_count
            and distinct_counts.get(c, 0) <= 50
        ]
    group_cols.sort(key=lambda c: distinct_counts.get(c, 0))

    # Prefer name/title text column for entity rankings (e.g. employee_name, product_name)
    entity_cols = [
        c for c in non_id_text_cols
        if c not in group_cols
    ] or group_cols or text_cols

    return {
        "columns": columns,
        "row_count": row_count,
        "numeric_cols": numeric_cols,
        "measure_cols": measure_cols,
        "date_cols": date_cols,
        "text_cols": text_cols,
        "group_cols": group_cols,
        "entity_cols": entity_cols,
        "distinct_counts": distinct_counts,
    }


def _build_uploaded_overview(table_name, info, dataset_record=None):
    """Build dynamic KPIs, charts, statistics, and records for an uploaded CSV."""
    meta = _analyze_uploaded_columns(table_name, info)
    table_ident = pg_sql.Identifier("uploaded", table_name)
    row_count = meta["row_count"]
    columns = meta["columns"]
    measure_cols = meta["measure_cols"]
    numeric_cols = meta["numeric_cols"]
    date_cols = meta["date_cols"]
    group_cols = meta["group_cols"]
    entity_cols = meta["entity_cols"]

    dataset_public_id = (
        str(dataset_record["dataset_id"])
        if dataset_record and dataset_record.get("dataset_id")
        else table_name
    )
    display_name = (
        dataset_record["display_name"]
        if dataset_record and dataset_record.get("display_name")
        else _humanize(_strip_upload_prefix(table_name))
    )

    if row_count == 0:
        return {
            "dataset": dataset_public_id,
            "display_name": display_name,
            "type": "uploaded",
            "is_empty": True,
            "row_count": 0,
            "column_count": len(columns),
            "columns": columns,
            "kpis": [
                {
                    "label": "Total rows",
                    "value": 0,
                    "format": "number",
                    "footnote": "Dataset contains no rows",
                    "highlight": True,
                },
                {
                    "label": "Columns",
                    "value": len(columns),
                    "format": "number",
                    "footnote": "Schema columns",
                },
            ],
            "trend": {"title": "Time trend", "subtitle": "No rows available", "rows": []},
            "primary_chart": {"title": "Top breakdown", "subtitle": "No rows available", "rows": []},
            "primary_breakdown": {"title": "Category breakdown", "subtitle": "No data", "columns": [], "rows": []},
            "secondary_breakdown": {"title": "Secondary breakdown", "subtitle": "No data", "columns": [], "rows": []},
            "column_stats": [],
            "sample_records": {"title": "Sample records", "columns": [c["name"] for c in columns], "rows": []},
            "suggested_questions": [],
        }

    primary_measure = measure_cols[0] if measure_cols else None
    secondary_measure = measure_cols[1] if len(measure_cols) > 1 else None
    primary_group = group_cols[0] if group_cols else (entity_cols[0] if entity_cols else None)
    secondary_group = group_cols[1] if len(group_cols) > 1 else None
    primary_entity = entity_cols[0] if entity_cols else primary_group

    # 1. Dynamic KPIs
    kpis = [
        {
            "label": "Total records",
            "value": row_count,
            "format": "number",
            "footnote": f"Rows in {display_name}",
            "highlight": True,
        },
        {
            "label": "Columns",
            "value": len(columns),
            "format": "number",
            "footnote": f"{len(numeric_cols)} numeric · {len(meta['text_cols'])} text",
        },
    ]

    if primary_measure:
        q_kpi = pg_sql.SQL(
            "SELECT AVG({m}), SUM({m}), MIN({m}), MAX({m}) FROM {t}"
        ).format(m=pg_sql.Identifier(primary_measure), t=table_ident)
        _, kpi_rows = _run_readonly_sql(q_kpi)
        avg_val, sum_val, min_val, max_val = kpi_rows[0]
        label_m = _humanize(primary_measure)
        kpis.extend([
            {
                "label": f"Avg {label_m}",
                "value": avg_val,
                "format": "number",
                "footnote": f"Range: {min_val} – {max_val}",
            },
            {
                "label": f"Total {label_m}",
                "value": sum_val,
                "format": "number",
                "footnote": f"Sum across {row_count} rows",
            },
            {
                "label": f"Max {label_m}",
                "value": max_val,
                "format": "number",
                "footnote": f"Highest {label_m.lower()}",
            },
        ])

    if secondary_measure:
        q_sec = pg_sql.SQL("SELECT AVG({m}) FROM {t}").format(
            m=pg_sql.Identifier(secondary_measure),
            t=table_ident,
        )
        _, sec_rows = _run_readonly_sql(q_sec)
        kpis.append({
            "label": f"Avg {_humanize(secondary_measure)}",
            "value": sec_rows[0][0],
            "format": "number",
            "footnote": "Secondary numeric metric",
        })
    elif primary_group:
        kpis.append({
            "label": f"Unique {_humanize(primary_group)}",
            "value": meta["distinct_counts"].get(primary_group, 0),
            "format": "number",
            "footnote": "Distinct categories",
        })

    # 2. Time-series / Secondary chart
    trend_payload = {
        "title": "Records over time",
        "subtitle": "Monthly activity",
        "metric_label": "Records",
        "rows": [],
    }
    if date_cols:
        date_col = date_cols[0]
        if primary_measure:
            q_trend = pg_sql.SQL(
                "SELECT TO_CHAR(DATE_TRUNC('month', {d}), 'Mon YYYY') AS label, "
                "DATE_TRUNC('month', {d}) AS sort_key, "
                "AVG({m}) AS value "
                "FROM {t} WHERE {d} IS NOT NULL "
                "GROUP BY DATE_TRUNC('month', {d}) "
                "ORDER BY sort_key;"
            ).format(
                d=pg_sql.Identifier(date_col),
                m=pg_sql.Identifier(primary_measure),
                t=table_ident,
            )
            trend_subtitle = f"Monthly average {_humanize(primary_measure).lower()} by {_humanize(date_col).lower()}"
            trend_metric = _humanize(primary_measure)
        else:
            q_trend = pg_sql.SQL(
                "SELECT TO_CHAR(DATE_TRUNC('month', {d}), 'Mon YYYY') AS label, "
                "DATE_TRUNC('month', {d}) AS sort_key, "
                "COUNT(*) AS value "
                "FROM {t} WHERE {d} IS NOT NULL "
                "GROUP BY DATE_TRUNC('month', {d}) "
                "ORDER BY sort_key;"
            ).format(d=pg_sql.Identifier(date_col), t=table_ident)
            trend_subtitle = f"Record count by {_humanize(date_col).lower()}"
            trend_metric = "Records"

        _, t_rows = _run_readonly_sql(q_trend)
        trend_payload = {
            "title": f"{trend_metric} over time",
            "subtitle": trend_subtitle,
            "metric_label": trend_metric,
            "rows": [{"label": str(r[0]), "value": r[2]} for r in t_rows],
        }
    elif secondary_group and primary_measure:
        q_sec_chart = pg_sql.SQL(
            "SELECT COALESCE(CAST({g} AS TEXT), 'Unknown') AS label, AVG({m}) AS value "
            "FROM {t} GROUP BY {g} ORDER BY value DESC LIMIT 10;"
        ).format(
            g=pg_sql.Identifier(secondary_group),
            m=pg_sql.Identifier(primary_measure),
            t=table_ident,
        )
        _, sc_rows = _run_readonly_sql(q_sec_chart)
        trend_payload = {
            "title": f"{_humanize(primary_measure)} by {_humanize(secondary_group)}",
            "subtitle": f"Average {_humanize(primary_measure).lower()} across {_humanize(secondary_group).lower()}",
            "metric_label": _humanize(primary_measure),
            "rows": [{"label": str(r[0]), "value": r[1]} for r in sc_rows],
        }

    # 3. Primary categorical or entity bar chart
    primary_chart = {
        "title": "Dataset breakdown",
        "subtitle": "No categorical or numeric chart columns detected",
        "metric_label": "Value",
        "rows": [],
    }
    if primary_group and primary_measure:
        q_pc = pg_sql.SQL(
            "SELECT COALESCE(CAST({g} AS TEXT), 'Unknown') AS label, "
            "AVG({m}) AS avg_value, COUNT(*) AS record_count "
            "FROM {t} GROUP BY {g} ORDER BY avg_value DESC LIMIT 10;"
        ).format(
            g=pg_sql.Identifier(primary_group),
            m=pg_sql.Identifier(primary_measure),
            t=table_ident,
        )
        _, pc_rows = _run_readonly_sql(q_pc)
        primary_chart = {
            "title": f"Avg {_humanize(primary_measure)} by {_humanize(primary_group)}",
            "subtitle": f"Comparing {_humanize(primary_group).lower()} groups",
            "metric_label": _humanize(primary_measure),
            "rows": [{"label": str(r[0]), "value": r[1], "count": r[2]} for r in pc_rows],
        }
    elif primary_entity and primary_measure:
        q_pc = pg_sql.SQL(
            "SELECT COALESCE(CAST({e} AS TEXT), 'Unknown') AS label, {m} AS value "
            "FROM {t} WHERE {m} IS NOT NULL ORDER BY {m} DESC LIMIT 10;"
        ).format(
            e=pg_sql.Identifier(primary_entity),
            m=pg_sql.Identifier(primary_measure),
            t=table_ident,
        )
        _, pc_rows = _run_readonly_sql(q_pc)
        primary_chart = {
            "title": f"Top {_humanize(primary_entity)} by {_humanize(primary_measure)}",
            "subtitle": "Highest recorded values",
            "metric_label": _humanize(primary_measure),
            "rows": [{"label": str(r[0]), "value": r[1]} for r in pc_rows],
        }
    elif primary_group:
        q_pc = pg_sql.SQL(
            "SELECT COALESCE(CAST({g} AS TEXT), 'Unknown') AS label, COUNT(*) AS value "
            "FROM {t} GROUP BY {g} ORDER BY value DESC LIMIT 10;"
        ).format(g=pg_sql.Identifier(primary_group), t=table_ident)
        _, pc_rows = _run_readonly_sql(q_pc)
        primary_chart = {
            "title": f"Records by {_humanize(primary_group)}",
            "subtitle": "Category counts",
            "metric_label": "Records",
            "rows": [{"label": str(r[0]), "value": r[1]} for r in pc_rows],
        }

    # 4. Breakdown tables
    primary_breakdown = {
        "title": "Primary dimension breakdown",
        "subtitle": "No categorical columns available",
        "columns": [],
        "rows": [],
    }
    if primary_group:
        if primary_measure:
            q_pb = pg_sql.SQL(
                "SELECT COALESCE(CAST({g} AS TEXT), 'Unknown') AS {g_alias}, "
                "ROUND(AVG({m})::numeric, 2) AS avg_value, "
                "COUNT(*) AS record_count, "
                "SUM({m}) AS total_value "
                "FROM {t} GROUP BY {g} ORDER BY avg_value DESC, record_count DESC LIMIT 20;"
            ).format(
                g=pg_sql.Identifier(primary_group),
                g_alias=pg_sql.Identifier(primary_group),
                m=pg_sql.Identifier(primary_measure),
                t=table_ident,
            )
            pb_cols, pb_rows = _run_readonly_sql(q_pb)
            pb_cols = [primary_group, f"avg_{primary_measure}", "record_count", f"total_{primary_measure}"]
        else:
            q_pb = pg_sql.SQL(
                "SELECT COALESCE(CAST({g} AS TEXT), 'Unknown') AS {g_alias}, COUNT(*) AS record_count "
                "FROM {t} GROUP BY {g} ORDER BY record_count DESC LIMIT 20;"
            ).format(
                g=pg_sql.Identifier(primary_group),
                g_alias=pg_sql.Identifier(primary_group),
                t=table_ident,
            )
            pb_cols, pb_rows = _run_readonly_sql(q_pb)

        primary_breakdown = {
            "title": f"{_humanize(primary_group)} breakdown",
            "subtitle": f"Distribution across {_humanize(primary_group).lower()}",
            "columns": pb_cols,
            "rows": pb_rows,
        }

    secondary_breakdown = {
        "title": "Secondary dimension breakdown",
        "subtitle": "No secondary categorical dimension detected",
        "columns": [],
        "rows": [],
    }
    if secondary_group:
        if primary_measure:
            q_sb = pg_sql.SQL(
                "SELECT COALESCE(CAST({g} AS TEXT), 'Unknown') AS {g_alias}, "
                "COUNT(*) AS record_count, "
                "ROUND(AVG({m})::numeric, 2) AS avg_value "
                "FROM {t} GROUP BY {g} ORDER BY record_count DESC LIMIT 20;"
            ).format(
                g=pg_sql.Identifier(secondary_group),
                g_alias=pg_sql.Identifier(secondary_group),
                m=pg_sql.Identifier(primary_measure),
                t=table_ident,
            )
            sb_cols, sb_rows = _run_readonly_sql(q_sb)
            sb_cols = [secondary_group, "record_count", f"avg_{primary_measure}"]
        else:
            q_sb = pg_sql.SQL(
                "SELECT COALESCE(CAST({g} AS TEXT), 'Unknown') AS {g_alias}, COUNT(*) AS record_count "
                "FROM {t} GROUP BY {g} ORDER BY record_count DESC LIMIT 20;"
            ).format(
                g=pg_sql.Identifier(secondary_group),
                g_alias=pg_sql.Identifier(secondary_group),
                t=table_ident,
            )
            sb_cols, sb_rows = _run_readonly_sql(q_sb)

        secondary_breakdown = {
            "title": f"{_humanize(secondary_group)} breakdown",
            "subtitle": f"Distribution across {_humanize(secondary_group).lower()}",
            "columns": sb_cols,
            "rows": sb_rows,
        }

    # 5. Column statistics
    column_stats = []
    for col_info in columns:
        col_name = col_info["name"]
        col_type = col_info["type"]
        col_ident = pg_sql.Identifier(col_name)
        if col_type in NUMERIC_PG_TYPES:
            q_st = pg_sql.SQL(
                "SELECT COUNT({c}), COUNT(DISTINCT {c}), MIN({c}), ROUND(AVG({c})::numeric, 2), MAX({c}) FROM {t}"
            ).format(c=col_ident, t=table_ident)
            _, st_rows = _run_readonly_sql(q_st)
            non_null, distinct_c, min_v, avg_v, max_v = st_rows[0]
            column_stats.append({
                "column": col_name,
                "type": col_type,
                "non_null_count": non_null,
                "distinct_count": distinct_c,
                "min": min_v,
                "avg": avg_v,
                "max": max_v,
            })
        else:
            q_st = pg_sql.SQL(
                "SELECT COUNT({c}), COUNT(DISTINCT {c}) FROM {t}"
            ).format(c=col_ident, t=table_ident)
            _, st_rows = _run_readonly_sql(q_st)
            non_null, distinct_c = st_rows[0]
            column_stats.append({
                "column": col_name,
                "type": col_type,
                "non_null_count": non_null,
                "distinct_count": distinct_c,
                "min": None,
                "avg": None,
                "max": None,
            })

    # 6. Top / sample records
    if primary_measure:
        q_sample = pg_sql.SQL(
            "SELECT * FROM {t} ORDER BY {m} DESC NULLS LAST LIMIT 10;"
        ).format(t=table_ident, m=pg_sql.Identifier(primary_measure))
        sample_title = f"Top records (by {_humanize(primary_measure).lower()})"
    else:
        q_sample = pg_sql.SQL("SELECT * FROM {t} LIMIT 10;").format(t=table_ident)
        sample_title = "Sample records"
    sample_cols, sample_rows = _run_readonly_sql(q_sample)

    # 7. Dynamic suggested questions based on actual columns
    suggested = []
    if primary_measure:
        suggested.append(f"What is the average {_humanize(primary_measure).lower()}?")
    if primary_group and primary_measure:
        suggested.append(
            f"Which {_humanize(primary_group).lower()} has the highest average {_humanize(primary_measure).lower()}?"
        )
    if secondary_group:
        suggested.append(f"How many records are in each {_humanize(secondary_group).lower()}?")
    elif primary_group:
        suggested.append(f"How many records are in each {_humanize(primary_group).lower()}?")
    if primary_measure:
        suggested.append(f"Show the top 5 records by {_humanize(primary_measure).lower()}.")

    return {
        "dataset": dataset_public_id,
        "display_name": display_name,
        "type": "uploaded",
        "is_empty": False,
        "row_count": row_count,
        "column_count": len(columns),
        "columns": columns,
        "kpis": kpis,
        "trend": trend_payload,
        "primary_chart": primary_chart,
        "primary_breakdown": primary_breakdown,
        "secondary_breakdown": secondary_breakdown,
        "column_stats": column_stats,
        "sample_records": {
            "title": sample_title,
            "columns": sample_cols,
            "rows": sample_rows,
        },
        "suggested_questions": suggested[:4],
    }


@router.get("/dashboard/datasets")
def list_dashboard_datasets(current_user: dict = Depends(get_current_user)):
    """Return only datasets authorized for the authenticated user."""
    return {"datasets": list_user_datasets(current_user)}


@router.get("/dashboard/dataset-overview")
def dataset_overview(
    dataset: Optional[str] = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    """Return dynamic overview metrics, charts, statistics, and sample rows for a dataset."""
    resolved_id, table_info, _, record = _validate_dataset_selection(current_user, dataset)

    with _rls_context_scope(user_context_from_user(current_user)):
        if resolved_id == "ecommerce":
            summary = dashboard_summary(dataset="ecommerce", current_user=current_user)
            trend = revenue_trend(dataset="ecommerce", current_user=current_user)
            top = top_products(limit=5, dataset="ecommerce", current_user=current_user)
            orders = order_analytics(dataset="ecommerce", current_user=current_user)
            refunds = refund_analytics(dataset="ecommerce", current_user=current_user)
            return {
                "dataset": "ecommerce",
                "display_name": "Original E-Commerce Database",
                "type": "ecommerce",
                "is_empty": False,
                "summary": summary,
                "revenue_trend": trend,
                "top_products": top,
                "order_analytics": orders,
                "refund_analytics": refunds,
                "suggested_questions": [
                    "What are the top 5 products by revenue?",
                    "How many refunds were issued?",
                    "Explain the return policy.",
                    "How many refunds were issued, and how are refunds processed?",
                ],
            }

        return _build_uploaded_overview(resolved_id, table_info, dataset_record=record)


@router.get("/dashboard/dataset-insights")
def dataset_insights(
    dataset: Optional[str] = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    """Generate AI business insights for the currently selected dataset."""
    resolved_id, table_info, _, record = _validate_dataset_selection(current_user, dataset)

    with _rls_context_scope(user_context_from_user(current_user)):
        if resolved_id == "ecommerce":
            top = top_products(limit=5, dataset="ecommerce", current_user=current_user)
            columns = ["product_name", "revenue"]
            rows = [(item["product_name"], item["revenue"]) for item in top]
            facts = calculate_result_facts(columns, rows)
            insights = generate_insights("What are the top 5 products by revenue?", facts)
            return {
                "dataset": "ecommerce",
                "insights": insights,
                "facts": facts,
            }

        overview = _build_uploaded_overview(resolved_id, table_info, dataset_record=record)
        public_id = str(record["dataset_id"])
        if overview["is_empty"]:
            return {
                "dataset": public_id,
                "insights": "The selected dataset has no rows yet.",
                "facts": {},
            }

        pb = overview.get("primary_breakdown", {})
        cols = pb.get("columns", [])
        rows = pb.get("rows", [])

        if not cols or not rows:
            sample = overview.get("sample_records", {})
            cols = sample.get("columns", [])
            rows = sample.get("rows", [])

        facts = calculate_result_facts(cols, rows)
        if "message" in facts:
            return {
                "dataset": public_id,
                "insights": f"{overview['display_name']} contains {overview['row_count']} rows across {overview['column_count']} columns.",
                "facts": facts,
            }

        question = (
            overview["suggested_questions"][0]
            if overview.get("suggested_questions")
            else f"Summarize key patterns in {overview['display_name']}."
        )
        insights = generate_insights(question, facts)
        return {
            "dataset": public_id,
            "insights": insights,
            "facts": facts,
        }


@router.get("/dashboard/summary")
def dashboard_summary(
    dataset: Optional[str] = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    resolved_id, table_info, _, record = _validate_dataset_selection(current_user, dataset)
    with _rls_context_scope(user_context_from_user(current_user)):
        if resolved_id != "ecommerce":
            overview = _build_uploaded_overview(resolved_id, table_info, dataset_record=record)
            return {
                "dataset": str(record["dataset_id"]),
                "row_count": overview["row_count"],
                "column_count": overview["column_count"],
                "kpis": overview["kpis"],
            }

        sql = """
            WITH order_totals AS (
                SELECT
                    order_id,
                    SUM(
                        quantity * unit_price
                        - COALESCE(discount_amount, 0)
                    ) AS order_revenue
                FROM order_items
                GROUP BY order_id
            )
            SELECT
                COALESCE(
                    (SELECT SUM(order_revenue) FROM order_totals),
                    0
                ) AS total_revenue,

                (SELECT COUNT(*) FROM orders) AS total_orders,

                (SELECT COUNT(*) FROM customers) AS total_customers,

                (SELECT COUNT(*) FROM returns) AS total_refunds,

                (
                    SELECT COALESCE(SUM(refund_amount), 0)
                    FROM returns
                ) AS total_refund_amount,

                COALESCE(
                    (SELECT AVG(order_revenue) FROM order_totals),
                    0
                ) AS average_order_value;
        """

        return run_dashboard_query(sql)[0]


@router.get("/dashboard/revenue-trend")
def revenue_trend(
    dataset: Optional[str] = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    resolved_id, table_info, _, record = _validate_dataset_selection(current_user, dataset)
    with _rls_context_scope(user_context_from_user(current_user)):
        if resolved_id != "ecommerce":
            return _build_uploaded_overview(resolved_id, table_info, dataset_record=record)["trend"]["rows"]

        sql = """
            SELECT
                TO_CHAR(DATE_TRUNC('month', o.order_date), 'Mon YYYY') AS month,
                DATE_TRUNC('month', o.order_date) AS month_sort,
                SUM(
                    oi.quantity * oi.unit_price
                    - COALESCE(oi.discount_amount, 0)
                ) AS revenue
            FROM orders o
            JOIN order_items oi ON o.order_id = oi.order_id
            GROUP BY DATE_TRUNC('month', o.order_date)
            ORDER BY month_sort;
        """

        return run_dashboard_query(sql)


@router.get("/dashboard/top-products")
def top_products(
    limit: int = Query(default=5, ge=1, le=50),
    dataset: Optional[str] = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    resolved_id, table_info, _, record = _validate_dataset_selection(current_user, dataset)
    with _rls_context_scope(user_context_from_user(current_user)):
        if resolved_id != "ecommerce":
            return _build_uploaded_overview(resolved_id, table_info, dataset_record=record)["primary_chart"]["rows"][:limit]

        sql = f"""
            SELECT
                p.product_name,
                SUM(
                    oi.quantity * oi.unit_price
                    - COALESCE(oi.discount_amount, 0)
                ) AS revenue
            FROM order_items oi
            JOIN products p ON oi.product_id = p.product_id
            GROUP BY p.product_id, p.product_name
            ORDER BY revenue DESC
            LIMIT {limit};
        """

        return run_dashboard_query(sql)


@router.get("/dashboard/order-analytics")
def order_analytics(
    dataset: Optional[str] = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    resolved_id, table_info, _, record = _validate_dataset_selection(current_user, dataset)
    with _rls_context_scope(user_context_from_user(current_user)):
        if resolved_id != "ecommerce":
            pb = _build_uploaded_overview(resolved_id, table_info, dataset_record=record)["primary_breakdown"]
            cols = pb.get("columns", [])
            return [dict(zip(cols, r)) for r in pb.get("rows", [])]

        sql = """
            SELECT
                status,
                COUNT(*) AS order_count
            FROM orders
            GROUP BY status
            ORDER BY order_count DESC;
        """

        return run_dashboard_query(sql)


@router.get("/dashboard/refund-analytics")
def refund_analytics(
    dataset: Optional[str] = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    resolved_id, table_info, _, record = _validate_dataset_selection(current_user, dataset)
    with _rls_context_scope(user_context_from_user(current_user)):
        if resolved_id != "ecommerce":
            sb = _build_uploaded_overview(resolved_id, table_info, dataset_record=record)["secondary_breakdown"]
            cols = sb.get("columns", [])
            return [dict(zip(cols, r)) for r in sb.get("rows", [])]

        sql = """
            SELECT
                COALESCE(reason, 'Unknown') AS reason,
                COUNT(*) AS return_count,
                COALESCE(SUM(refund_amount), 0) AS refund_amount
            FROM returns
            GROUP BY COALESCE(reason, 'Unknown')
            ORDER BY return_count DESC;
        """

        return run_dashboard_query(sql)


@router.get("/system/info")
def system_info(current_user: dict = Depends(get_current_user)):
    database = run_dashboard_query("SELECT 1 AS connected;", user_context=user_context_from_user(current_user))

    return {
        "backend": "FastAPI",
        "status": "running",
        "database": "PostgreSQL",
        "database_status": (
            "connected" if database[0]["connected"] == 1 else "disconnected"
        )
    }
