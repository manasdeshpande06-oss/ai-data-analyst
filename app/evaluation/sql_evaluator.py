"""Text-to-SQL end-to-end evaluator for Datrix."""

from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import sys
import time

from app.data_pipeline import run_data_question
from app.evaluation.benchmark import SQL_BENCHMARK
from app.llm_client import get_gemini_model
from app.sql_validator import validate_sql

RESULTS_PATH = Path(__file__).parent / "reference_results.json"
REPORT_PATH = Path(__file__).parent / "sql_evaluation_report.json"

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

NUMERIC_TOLERANCE = Decimal("0.01")


def normalize_cell(value):
    """Normalize a single DB/JSON cell into a typed comparable representation."""
    if value is None:
        return ("null", None)
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, (int, float, Decimal)):
        try:
            dec = Decimal(str(value))
            return ("num", dec)
        except InvalidOperation:
            return ("str", str(value))
    if isinstance(value, (date, datetime)):
        return ("str", value.isoformat())
    if isinstance(value, str):
        return ("str", value.strip())
    return ("other", str(value))


def _row_sort_key(row) -> str:
    """Build a deterministic canonical sort key resilient to NULLs and numeric precisions."""
    parts = []
    for cell in row:
        kind, val = normalize_cell(cell)
        if kind == "null":
            parts.append("0:")
        elif kind == "num":
            quantized = val.quantize(NUMERIC_TOLERANCE)
            parts.append(f"1:{quantized:f}")
        elif kind == "bool":
            parts.append(f"2:{1 if val else 0}")
        else:
            parts.append(f"3:{val}")
    return json.dumps(parts)


def normalize_rows(rows, order_sensitive: bool = False):
    """Normalize rows, sorting canonically only when row order is not semantically fixed."""
    tuples = [tuple(row) for row in rows]
    if order_sensitive:
        return tuples
    return sorted(tuples, key=_row_sort_key)


def values_equal(actual_value, expected_value) -> bool:
    """Compare two cell values with NULL strictness and Decimal precision tolerance."""
    a_kind, a_val = normalize_cell(actual_value)
    e_kind, e_val = normalize_cell(expected_value)

    if a_kind == "null" or e_kind == "null":
        return a_kind == e_kind
    if a_kind == "bool" or e_kind == "bool":
        return a_kind == e_kind and a_val == e_val
    if a_kind == "num" and e_kind == "num":
        return abs(a_val - e_val) <= NUMERIC_TOLERANCE
    if a_kind == e_kind:
        return a_val == e_val
    return False


def compare_results(actual_rows, expected_rows, order_sensitive: bool = False) -> bool:
    """Compare actual and expected query results with careful normalization."""
    if actual_rows is None or expected_rows is None:
        return False

    actual = normalize_rows(actual_rows, order_sensitive=order_sensitive)
    expected = normalize_rows(expected_rows, order_sensitive=order_sensitive)

    if len(actual) != len(expected):
        return False

    for actual_row, expected_row in zip(actual, expected):
        if len(actual_row) != len(expected_row):
            return False
        for actual_value, expected_value in zip(actual_row, expected_row):
            if not values_equal(actual_value, expected_value):
                return False

    return True


def classify_pipeline_error(ai_result: dict) -> str:
    """Distinguish SQL generation/validation failures from DB execution failures."""
    if ai_result.get("clarification_needed"):
        return "sql_generation_failure"

    error_text = str(ai_result.get("error") or "")
    lower_err = error_text.lower()
    generated_sql = ai_result.get("sql")

    if (
        "temporarily unavailable" in lower_err
        or "timed out" in lower_err
        or "connection" in lower_err
    ):
        return "execution_failure"

    if not generated_sql:
        return "sql_generation_failure"

    validation_prefixes = (
        "sql syntax",
        "invalid sql",
        "only select",
        "multiple sql",
        "use of function",
        "undefined table",
        "access to schema",
        "access to table",
        "sql references column",
        "invalid cast",
        "do not call",
        "sql correction failed",
        "could not generate sql",
    )
    if any(prefix in lower_err for prefix in validation_prefixes):
        return "sql_generation_failure"

    valid, _ = validate_sql(generated_sql, allowed_tables=ECOMMERCE_TABLES)
    if not valid:
        return "sql_generation_failure"

    return "execution_failure"


def _load_reference_map(results_path: Path = RESULTS_PATH) -> dict[int, dict]:
    if not results_path.exists():
        return {}
    raw = json.loads(results_path.read_text(encoding="utf-8"))
    return {int(entry["id"]): entry for entry in raw if "id" in entry}


def _to_json_safe_rows(rows, max_rows: int = 20):
    converted = []
    for row in (rows or [])[:max_rows]:
        safe_row = []
        for val in row:
            if isinstance(val, Decimal):
                safe_row.append(float(val))
            elif isinstance(val, (date, datetime)):
                safe_row.append(val.isoformat())
            else:
                safe_row.append(val)
        converted.append(safe_row)
    return converted


def evaluate_single_case(
    test: dict,
    reference: dict | None,
    runner=run_data_question,
) -> dict:
    """Evaluate one benchmark question against its verified reference result."""
    test_id = test["id"]
    difficulty = test.get("difficulty", "unknown")
    category = test.get("category", "unknown")
    order_sensitive = bool(test.get("order_sensitive", False))

    if reference is None:
        return {
            "id": test_id,
            "question": test["question"],
            "difficulty": difficulty,
            "category": category,
            "order_sensitive": order_sensitive,
            "status": "reference_missing",
            "error": "No verified entry found in reference_results.json for this benchmark ID.",
        }

    try:
        ai_result = runner(test["question"], dataset="ecommerce")
    except Exception as exc:
        return {
            "id": test_id,
            "question": test["question"],
            "difficulty": difficulty,
            "category": category,
            "order_sensitive": order_sensitive,
            "status": "execution_failure",
            "error": f"{type(exc).__name__}: {exc}",
        }

    if ai_result.get("clarification_needed") or "error" in ai_result:
        status = classify_pipeline_error(ai_result)
        return {
            "id": test_id,
            "question": test["question"],
            "difficulty": difficulty,
            "category": category,
            "order_sensitive": order_sensitive,
            "status": status,
            "generated_sql": ai_result.get("sql"),
            "error": ai_result.get("error") or ai_result.get("message"),
        }

    actual_cols = ai_result.get("columns") or []
    expected_cols = reference.get("columns") or []
    actual_rows = ai_result.get("rows") or []
    expected_rows = reference.get("expected_rows") or []

    col_match = len(actual_cols) == len(expected_cols)
    rows_match = compare_results(
        actual_rows,
        expected_rows,
        order_sensitive=order_sensitive,
    )
    if col_match and rows_match:
        return {
            "id": test_id,
            "question": test["question"],
            "difficulty": difficulty,
            "category": category,
            "order_sensitive": order_sensitive,
            "status": "passed",
            "generated_sql": ai_result.get("sql"),
            "row_count": len(actual_rows),
        }

    return {
        "id": test_id,
        "question": test["question"],
        "difficulty": difficulty,
        "category": category,
        "order_sensitive": order_sensitive,
        "status": "incorrect_result",
        "generated_sql": ai_result.get("sql"),
        "expected_columns": expected_cols,
        "actual_columns": actual_cols,
        "expected_rows_preview": _to_json_safe_rows(expected_rows, max_rows=5),
        "actual_rows_preview": _to_json_safe_rows(actual_rows, max_rows=5),
        "error": (
            "Column count mismatch"
            if not col_match
            else f"Result mismatch (expected {len(expected_rows)} rows, got {len(actual_rows)})"
        ),
    }


def summarize_sql_results(case_results: list[dict], reference_count: int) -> dict:
    """Aggregate SQL evaluation outcomes without excluding any failed/skipped case."""
    total = len(case_results)
    counts = defaultdict(int)
    by_difficulty = defaultdict(lambda: {"total": 0, "passed": 0})
    by_category = defaultdict(lambda: {"total": 0, "passed": 0})

    for item in case_results:
        status = item["status"]
        counts[status] += 1

        diff = item.get("difficulty", "unknown")
        by_difficulty[diff]["total"] += 1
        if status == "passed":
            by_difficulty[diff]["passed"] += 1

        cat = item.get("category", "unknown")
        by_category[cat]["total"] += 1
        if status == "passed":
            by_category[cat]["passed"] += 1

    passed = counts["passed"]
    incorrect = counts["incorrect_result"]
    sql_gen_failures = counts["sql_generation_failure"]
    exec_failures = counts["execution_failure"]
    ref_missing = counts["reference_missing"]

    executed_cleanly = passed + incorrect
    result_accuracy = round((passed / total * 100), 2) if total else 0.0
    execution_success = round((executed_cleanly / total * 100), 2) if total else 0.0

    for bucket in (by_difficulty, by_category):
        for stats in bucket.values():
            stats["accuracy_pct"] = round(
                (stats["passed"] / stats["total"] * 100) if stats["total"] else 0.0,
                2,
            )

    return {
        "evaluation_date": datetime.now(timezone.utc).isoformat(),
        "gemini_model": get_gemini_model(),
        "dataset": "ecommerce (public: 11 tables)",
        "reference_results_count": reference_count,
        "total_evaluated": total,
        "correct": passed,
        "incorrect_results": incorrect,
        "sql_generation_failures": sql_gen_failures,
        "execution_failures": exec_failures,
        "reference_missing": ref_missing,
        "result_accuracy_pct": result_accuracy,
        "execution_success_pct": execution_success,
        "by_difficulty": dict(by_difficulty),
        "by_category": dict(by_category),
        "results": case_results,
    }


def run_sql_evaluation(
    results_path: Path = RESULTS_PATH,
    report_path: Path = REPORT_PATH,
    request_delay: float = 0.0,
) -> dict | None:
    if not results_path.exists():
        print("Reference results not found. Run `python -m app.evaluation.evaluate` first.")
        return None

    ref_map = _load_reference_map(results_path)

    print("\n" + "=" * 72)
    print("DATRIX — TEXT-TO-SQL ACCURACY EVALUATION")
    print("=" * 72)
    print(f"Benchmark cases: {len(SQL_BENCHMARK)} | Reference entries: {len(ref_map)}")

    case_results = []
    for test in SQL_BENCHMARK:
        ref = ref_map.get(int(test["id"]))
        print(f"\nTest {test['id']:02d} [{test.get('difficulty', 'unknown')}]: {test['question']}")
        outcome = evaluate_single_case(test, ref)
        case_results.append(outcome)
        print(f"Status: {outcome['status'].upper()}")
        if outcome.get("error"):
            print(f"Detail: {outcome['error']}")
        if request_delay > 0 and outcome["status"] != "reference_missing":
            time.sleep(request_delay)

    report = summarize_sql_results(case_results, reference_count=len(ref_map))
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\n" + "=" * 72)
    print("SQL EVALUATION SUMMARY")
    print("=" * 72)
    print(f"Evaluation date:         {report['evaluation_date']}")
    print(f"Gemini model:            {report['gemini_model']}")
    print(f"Total evaluated:         {report['total_evaluated']}")
    print(f"Correct results:         {report['correct']}")
    print(f"Incorrect results:       {report['incorrect_results']}")
    print(f"SQL generation failures: {report['sql_generation_failures']}")
    print(f"Execution failures:      {report['execution_failures']}")
    print(f"Reference missing:       {report['reference_missing']}")
    print(f"Result accuracy:         {report['result_accuracy_pct']:.2f}%")
    print(f"Execution success:       {report['execution_success_pct']:.2f}%")
    print("\nBy Difficulty:")
    for diff, stats in sorted(report["by_difficulty"].items()):
        print(f"  - {diff:10s}: {stats['passed']}/{stats['total']} ({stats['accuracy_pct']:.2f}%)")
    print(f"\nReport saved to: {report_path}")
    print("=" * 72)

    return report


if __name__ == "__main__":
    args = sys.argv[1:]
    delay = 4.2
    if "--delay" in args:
        idx = args.index("--delay")
        if idx + 1 < len(args):
            delay = max(0.0, float(args[idx + 1]))
    summary = run_sql_evaluation(request_delay=delay)
    if summary is None:
        sys.exit(1)
