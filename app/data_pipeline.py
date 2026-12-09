import logging
import time

import psycopg2

from app.schema_retriever import select_tables_with_ambiguity_check
from app.sql_generator import generate_sql, correct_sql
from app.sql_validator import validate_sql
from app.sql_executor import (
    execute_sql,
    validate_sql_against_database
)

logger = logging.getLogger(__name__)
perf_logger = logging.getLogger("ai_analyst.perf")


def run_data_question(
    question,
    dataset=None,
    user_context=None,
    allowed_uploaded_tables=None,
):

    print("\n" + "=" * 70)
    print("AI DATA ANALYST")
    print("=" * 70)

    t_schema0 = time.perf_counter()
    try:
        selection = select_tables_with_ambiguity_check(
            question,
            dataset=dataset,
            allowed_uploaded_tables=allowed_uploaded_tables,
        )
    except (psycopg2.Error, RuntimeError) as exc:
        logger.error("Schema selection failed (%s): %s", type(exc).__name__, exc)
        return {
            "error": "Database schema is temporarily unavailable. Please try again shortly."
        }
    schema_ms = (time.perf_counter() - t_schema0) * 1000

    if selection.get("ambiguous"):
        return {
            "clarification_needed": True,
            "message": selection["message"],
            "candidate_tables": selection["candidate_tables"],
        }

    retrieved_schema = selection.get("tables") or {}
    if not retrieved_schema:
        return {
            "error": selection.get("message")
            or "No matching tables or columns were found for this question in the active dataset."
        }

    allowed_sql_tables = None
    try:
        if dataset == "ecommerce":
            from app.schema_inspector import inspect_database
            full_schema = inspect_database()
            allowed_sql_tables = {
                name for name, info in full_schema.items()
                if not (name.startswith("uploaded_") or info.get("schema") == "uploaded")
            }
        elif dataset:
            allowed_sql_tables = {dataset}
        elif allowed_uploaded_tables is not None:
            from app.schema_inspector import inspect_database
            full_schema = inspect_database()
            public_names = {
                name for name, info in full_schema.items()
                if not (name.startswith("uploaded_") or info.get("schema") == "uploaded")
            }
            allowed_sql_tables = public_names | set(allowed_uploaded_tables)
    except (psycopg2.Error, RuntimeError) as exc:
        logger.error("Allowed table lookup failed (%s): %s", type(exc).__name__, exc)
        return {
            "error": "Database schema is temporarily unavailable. Please try again shortly."
        }

    # 1. Generate SQL
    print("\n[1] Generating SQL...")

    t_sql0 = time.perf_counter()
    sql = generate_sql(question, dataset=dataset, retrieved_schema=retrieved_schema)
    sql_gen_ms = (time.perf_counter() - t_sql0) * 1000

    if not sql:
        return {
            "error": "Could not generate SQL."
        }

    print("\nGenerated SQL:")
    print(sql)

    # 2. Validate and correct SQL
    print("\n[2] Validating SQL...")

    max_attempts = 2
    result = None
    t_val0 = time.perf_counter()

    column_types = {
        col["name"].lower(): col["type"].lower()
        for info in retrieved_schema.values()
        for col in info.get("columns", [])
        if col.get("name") and col.get("type")
    }

    for attempt in range(max_attempts + 1):

        valid, message = validate_sql(
            sql,
            allowed_tables=allowed_sql_tables,
            column_types=column_types,
        )

        if not valid:
            error_message = message
            print("\nSQL validation failed:", error_message)

        else:
            print("SQL syntax validation passed.")

            schema_valid, schema_message = (
                validate_sql_against_database(sql, user_context=user_context)
            )

            if schema_valid:
                print("Database schema validation passed.")
                break

            error_message = schema_message
            print("Database schema validation failed:")
            print(error_message)

        if attempt == max_attempts:
            return {
                "error": error_message,
                "sql": sql
            }

        print(
            f"\nAttempting SQL correction "
            f"({attempt + 1}/{max_attempts})..."
        )

        t_corr0 = time.perf_counter()
        corrected_sql = correct_sql(
            question,
            sql,
            error_message,
            dataset=dataset,
            retrieved_schema=retrieved_schema,
        )
        sql_gen_ms += (time.perf_counter() - t_corr0) * 1000

        if not corrected_sql:
            return {
                "error": "SQL correction failed.",
                "sql": sql
            }

        sql = corrected_sql

        print("\nCorrected SQL:")
        print(sql)

    sql_val_ms = (time.perf_counter() - t_val0) * 1000

    # 3. Execute validated SQL
    print("\n[3] Executing SQL...")

    t_exec0 = time.perf_counter()
    result = execute_sql(sql, user_context=user_context)
    sql_exec_ms = (time.perf_counter() - t_exec0) * 1000

    perf_logger.info(
        "data_pipeline schema_ms=%.1f sql_gen_ms=%.1f sql_val_ms=%.1f sql_exec_ms=%.1f",
        schema_ms,
        sql_gen_ms,
        sql_val_ms,
        sql_exec_ms,
    )

    if "error" in result:
        print("Database error:")
        print(result["error"])

        return {
            "error": result["error"],
            "sql": sql
        }

    # 5. Display results
    print("\n[5] Query Results")
    print("-" * 70)

    print("Columns:")
    print(result["columns"])

    print("\nRows:")

    for row in result["rows"]:
        print(row)

    return {
        "sql": sql,
        "columns": result["columns"],
        "rows": result["rows"]
    }


if __name__ == "__main__":

    question = input("\nAsk your data question: ")

    run_data_question(question)
