from app.schema_retriever import select_tables_with_ambiguity_check
from app.sql_generator import generate_sql, correct_sql
from app.sql_validator import validate_sql
from app.sql_executor import (
    execute_sql,
    validate_sql_against_database
)


def run_data_question(question, dataset=None):

    print("\n" + "=" * 70)
    print("AI DATA ANALYST")
    print("=" * 70)

    selection = select_tables_with_ambiguity_check(question, dataset=dataset)
    if selection.get("ambiguous"):
        return {
            "clarification_needed": True,
            "message": selection["message"],
            "candidate_tables": selection["candidate_tables"],
        }

    # 1. Generate SQL
    print("\n[1] Generating SQL...")

    sql = generate_sql(question, dataset=dataset)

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

    for attempt in range(max_attempts + 1):

        valid, message = validate_sql(sql)

        if not valid:
            error_message = message
            print("\nSQL validation failed:", error_message)

        else:
            print("SQL syntax validation passed.")

            schema_valid, schema_message = (
                validate_sql_against_database(sql)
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

        corrected_sql = correct_sql(
            question,
            sql,
            error_message,
            dataset=dataset,
        )

        if not corrected_sql:
            return {
                "error": "SQL correction failed.",
                "sql": sql
            }

        sql = corrected_sql

        print("\nCorrected SQL:")
        print(sql)

    # 3. Execute validated SQL
    print("\n[3] Executing SQL...")

    result = execute_sql(sql)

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
