import json
from app.data_pipeline import run_data_question
from app.result_analyzer import (
    analyze_result,
    calculate_result_facts
)
from app.chart_generator import generate_chart
from app.insight_generator import generate_insights


def convert_value(value):
    if value is None:
        return None

    if type(value).__name__ == "Decimal":
        return float(value)

    return value


def run_query_pipeline(question, dataset=None):
    result = run_data_question(question, dataset=dataset)

    if result.get("clarification_needed"):
        return result

    if "error" in result:
        return result

    # Analyze SQL results
    analysis = analyze_result(
        result["columns"],
        result["rows"],
        question
    )

    # Calculate numerical facts using Python
    result_facts = calculate_result_facts(
        result["columns"],
        result["rows"]
    )

    # Generate chart
    chart = generate_chart(analysis)
    
    # Convert Plotly chart into JSON-compatible dictionary
    chart_json = json.loads(chart.to_json()) if chart is not None else None

    # Generate natural-language business insights
    insights = generate_insights(
        question,
        result_facts
    )

    # Convert Decimal values for JSON compatibility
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
        "insights": insights,
        "chart_available": chart is not None,
        "chart": chart_json
    }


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
