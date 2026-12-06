from decimal import Decimal
import json
from pathlib import Path

from app.evaluation.benchmark import SQL_BENCHMARK
from app.data_pipeline import run_data_question
from app.sql_executor import execute_sql


RESULTS_PATH = Path(__file__).parent / "reference_results.json"


def normalize_rows(rows):
    """Normalize rows so database results can be compared."""
    return sorted(
        [tuple(row) for row in rows],
        key=lambda row: json.dumps(row, sort_keys=True, default=str)
    )


def compare_results(actual_rows, expected_rows):
    """Compare actual and expected query results."""
    actual = normalize_rows(actual_rows)
    expected = normalize_rows(expected_rows)

    if len(actual) != len(expected):
        return False

    for actual_row, expected_row in zip(actual, expected):
        if len(actual_row) != len(expected_row):
            return False

        for actual_value, expected_value in zip(actual_row, expected_row):
            if isinstance(actual_value, (int, float, Decimal)) and isinstance(
                expected_value, (int, float, Decimal)
            ):
                if abs(
                    Decimal(str(actual_value)) -
                    Decimal(str(expected_value))
                ) > Decimal("0.01"):
                    return False
            elif actual_value != expected_value:
                return False

    return True



def run_sql_evaluation():
    if not RESULTS_PATH.exists():
        print("Reference results not found. Run evaluate.py first.")
        return

    with open(RESULTS_PATH, "r", encoding="utf-8") as file:
        reference_results = json.load(file)

    print("\n" + "=" * 70)
    print("AI DATA ANALYST - SQL ACCURACY EVALUATION")
    print("=" * 70)

    passed = 0
    failed = 0
    execution_errors = 0

    for test, reference in zip(SQL_BENCHMARK, reference_results):
        print(f"\nTest {test['id']}: {test['question']}")

        try:
            ai_result = run_data_question(test["question"])

            if "error" in ai_result:
                print("Status: EXECUTION FAILED")
                print("Error:", ai_result["error"])
                execution_errors += 1
                failed += 1
                continue

            is_correct = (
            len(ai_result["columns"]) == len(reference["columns"])
            and compare_results(
                ai_result["rows"],
                reference["expected_rows"]
            )
)

            if is_correct:
                print("Status: PASSED")
                passed += 1
            else:
                print("Status: INCORRECT RESULT")
                print("Expected:", reference["expected_rows"])
                print("Actual:", ai_result["rows"])
                failed += 1

        except Exception as error:
            print("Status: ERROR")
            print("Error:", str(error))
            execution_errors += 1
            failed += 1

    total = passed + failed

    accuracy = (passed / total * 100) if total else 0
    execution_success = (
        (total - execution_errors) / total * 100
        if total else 0
    )

    print("\n" + "=" * 70)
    print("EVALUATION SUMMARY")
    print("=" * 70)
    print(f"Total questions:       {total}")
    print(f"Correct results:       {passed}")
    print(f"Incorrect/failed:      {failed}")
    print(f"Execution errors:      {execution_errors}")
    print(f"Result accuracy:       {accuracy:.2f}%")
    print(f"Execution success:     {execution_success:.2f}%")
    print("=" * 70)


if __name__ == "__main__":
    run_sql_evaluation()
