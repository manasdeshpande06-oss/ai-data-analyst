import json
import logging
import time
from app.data_pipeline import run_data_question
from app.result_analyzer import (
    analyze_result,
    calculate_result_facts
)
from app.chart_generator import generate_chart
from app.insight_generator import generate_insights

logger = logging.getLogger(__name__)
perf_logger = logging.getLogger("ai_analyst.perf")


def convert_value(value):
    if value is None:
        return None

    if type(value).__name__ == "Decimal":
        return float(value)

    return value


def prepare_data_payload(
    question,
    dataset=None,
    user_context=None,
    allowed_uploaded_tables=None,
):
    """Run SQL generation/execution, analysis, facts, and chart generation without insights."""
    result = run_data_question(
        question,
        dataset=dataset,
        user_context=user_context,
        allowed_uploaded_tables=allowed_uploaded_tables,
    )

    if result.get("clarification_needed") or "error" in result:
        return result

    analysis = analyze_result(
        result["columns"],
        result["rows"],
        question,
    )
    result_facts = calculate_result_facts(
        result["columns"],
        result["rows"],
        question=question,
    )
    chart = None
    chart_json = None
    try:
        chart = generate_chart(analysis)
        chart_json = json.loads(chart.to_json()) if chart is not None else None
    except Exception as exc:
        logger.warning("Chart generation skipped: %s", type(exc).__name__)
        chart = None
        chart_json = None

    rows = [
        [convert_value(value) for value in row]
        for row in result["rows"]
    ]

    return {
        "question": question,
        "sql": result["sql"],
        "columns": result["columns"],
        "rows": rows,
        "analysis": analysis,
        "result_facts": result_facts,
        "chart_available": chart is not None,
        "chart": chart_json,
    }


def run_query_pipeline(
    question,
    dataset=None,
    user_context=None,
    allowed_uploaded_tables=None,
):
    t0 = time.perf_counter()
    payload = prepare_data_payload(
        question,
        dataset=dataset,
        user_context=user_context,
        allowed_uploaded_tables=allowed_uploaded_tables,
    )
    if payload.get("clarification_needed") or "error" in payload:
        return payload

    t_ins0 = time.perf_counter()
    insights = generate_insights(
        question,
        payload["result_facts"],
    )
    insights_ms = (time.perf_counter() - t_ins0) * 1000
    total_ms = (time.perf_counter() - t0) * 1000
    perf_logger.info(
        "query_pipeline insights_ms=%.1f total_ms=%.1f rows=%d",
        insights_ms,
        total_ms,
        len(payload.get("rows", [])),
    )

    payload["insights"] = insights
    return payload


if __name__ == "__main__":

    question = input("\nAsk your data question: ")

    result = run_query_pipeline(question)

    print("\n" + "=" * 60)
    print("FINAL QUERY PIPELINE RESULT")
    print("=" * 60)

    if "error" in result:
        print("\nError:")
        print(result["error"])

    else:
        print("\nQuestion:")
        print(result["question"])

        print("\nGenerated SQL:")
        print(result["sql"])

        print("\nAnalysis:")
        print(result["analysis"])

        print("\nNumerical Result Facts:")
        print(result["result_facts"])

        print("\nBusiness Insights:")
        print(result["insights"])

        print("\nChart:")
        print(
            "Plotly chart generated successfully!"
            if result["chart_available"]
            else "No chart generated."
        )

        print("\nPipeline completed successfully!")
