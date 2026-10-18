from app.data_pipeline import run_data_question
from app.result_analyzer import analyze_result
from app.chart_generator import generate_chart


def convert_value(value):
    """
    Convert database values into JSON-friendly Python values.
    """

    if value is None:
        return None

    # PostgreSQL Decimal → float
    if hasattr(value, "as_integer_ratio"):
        return value

    # Decimal does not reliably need this check across Python versions,
    # so use the type name as a safe fallback.
    if type(value).__name__ == "Decimal":
        return float(value)

    return value


def run_query_pipeline(question):

    # Step 1: Run DATA pipeline
    result = run_data_question(question)

    if "error" in result:
        return result

    # Step 2: Analyze result
    analysis = analyze_result(
        result["columns"],
        result["rows"]
    )

    # Step 3: Generate chart
    chart = generate_chart(analysis)

    # Convert database rows to JSON-friendly values
    rows = [
        [convert_value(value) for value in row]
        for row in result["rows"]
    ]

    # We don't return the Plotly Figure itself through the API.
    # The frontend will use the analysis + rows to render the chart.
    return {
        "question": question,
        "sql": result["sql"],
        "columns": result["columns"],
        "rows": rows,
        "analysis": analysis,
        "chart_available": chart is not None
    }


if __name__ == "__main__":

    question = input("\nAsk your data question: ")

    result = run_query_pipeline(question)

    print("\n")
    print("=" * 60)
    print("FINAL QUERY PIPELINE RESULT")
    print("=" * 60)

    if "error" in result:

        print("ERROR:", result["error"])

    else:

        print("\nQuestion:")
        print(result["question"])

        print("\nGenerated SQL:")
        print(result["sql"])

        print("\nAnalysis:")
        print(result["analysis"])

        print("\nChart:")

        if result["chart_available"]:
            print("Plotly chart generated successfully!")
        else:
            print("No chart generated.")

        print("\nPipeline completed successfully!")