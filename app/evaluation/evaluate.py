"""Generate and verify reference results for the Datrix Text-to-SQL benchmark."""

from datetime import date, datetime
from decimal import Decimal
import json
from pathlib import Path
import sys

from app.evaluation.benchmark import SQL_BENCHMARK
from app.sql_executor import execute_sql
from app.sql_validator import validate_sql

RESULTS_PATH = Path(__file__).parent / "reference_results.json"

ECOMMERCE_TABLES = {
    "customers",
    "sellers",
    "categories",
    "products",
    "discounts",
    "orders",
    "order_items",
    "payments",
    "shipments",
    "returns",
    "reviews",
}


def convert_value(value):
    """Convert PostgreSQL Python values into JSON-serializable canonical values."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def run_reference_queries(save: bool = True) -> tuple[list[dict], list[dict]]:
    """Validate and execute all reference SQL queries against PostgreSQL."""
    print("\n" + "=" * 72)
    print("DATRIX — TEXT-TO-SQL REFERENCE VERIFICATION")
    print("=" * 72)

    reference_results: list[dict] = []
    failures: list[dict] = []

    for test in SQL_BENCHMARK:
        test_id = test["id"]
        print(f"\nTest {test_id:02d} [{test.get('difficulty', 'unknown')}]: {test['question']}")

        valid, msg = validate_sql(test["expected_sql"], allowed_tables=ECOMMERCE_TABLES)
        if not valid:
            print(f"Status: VALIDATION FAILED ({msg})")
            failures.append({"id": test_id, "stage": "validation", "error": msg})
            continue

        result = execute_sql(test["expected_sql"])
        if "error" in result:
            print(f"Status: EXECUTION FAILED ({result['error']})")
            failures.append({"id": test_id, "stage": "execution", "error": result["error"]})
            continue

        rows = [
            [convert_value(value) for value in row]
            for row in result["rows"]
        ]

        test_result = {
            "id": test_id,
            "question": test["question"],
            "difficulty": test.get("difficulty"),
            "category": test.get("category"),
            "order_sensitive": bool(test.get("order_sensitive", False)),
            "columns": result["columns"],
            "expected_rows": rows,
        }
        reference_results.append(test_result)
        print(f"Status: SUCCESS ({len(rows)} row(s), columns={result['columns']})")

    if save and not failures and len(reference_results) == len(SQL_BENCHMARK):
        RESULTS_PATH.write_text(
            json.dumps(reference_results, indent=4, default=str),
            encoding="utf-8",
        )
        print(f"\nReference results saved to: {RESULTS_PATH}")
    elif save and failures:
        print(
            "\nRefusing to overwrite reference_results.json because "
            f"{len(failures)} reference query(ies) failed."
        )

    print("\n" + "=" * 72)
    print(f"Verified: {len(reference_results)} / {len(SQL_BENCHMARK)} reference queries")
    if failures:
        print(f"Failures: {len(failures)}")
    print("=" * 72)

    return reference_results, failures


if __name__ == "__main__":
    _, errs = run_reference_queries(save=True)
    if errs:
        sys.exit(1)
