
import json
from pathlib import Path
from decimal import Decimal
from datetime import date, datetime

from app.evaluation.benchmark import SQL_BENCHMARK
from app.sql_executor import execute_sql


RESULTS_PATH = Path(__file__).parent / "reference_results.json"


def convert_value(value):
    if isinstance(value, Decimal):
        return float(value)

    if isinstance(value, (date, datetime)):
        return value.isoformat()

    return value


def run_reference_queries():
    print("\n" + "=" * 65)
    print("AI DATA ANALYST - EVALUATION BENCHMARK")
    print("=" * 65)

    reference_results = []

    for test in SQL_BENCHMARK:
        print(f"\nTest {test['id']}: {test['question']}")

        result = execute_sql(test["expected_sql"])

        if "error" in result:
            print("Status: FAILED")
            print("Error:", result["error"])
            continue

        rows = [
            [convert_value(value) for value in row]
            for row in result["rows"]
        ]

        test_result = {
            "id": test["id"],
            "question": test["question"],
            "columns": result["columns"],
            "expected_rows": rows
        }

        reference_results.append(test_result)

        print("Status: SUCCESS")
        print("Expected result:")
        print(json.dumps(rows, indent=2, default=str))

    RESULTS_PATH.write_text(
        json.dumps(reference_results, indent=4, default=str),
        encoding="utf-8"
    )

    print("\nReference results saved to:")
    print(RESULTS_PATH)

    print("\n" + "=" * 65)
    print(
        f"Completed: {len(reference_results)} / "
        f"{len(SQL_BENCHMARK)} reference queries"
    )
    print("=" * 65)

    return reference_results


if __name__ == "__main__":
    run_reference_queries()
