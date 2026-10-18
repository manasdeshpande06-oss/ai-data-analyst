from app.sql_generator import generate_sql
from app.sql_validator import validate_sql
from app.sql_executor import execute_sql


def run_data_question(question):

    print("\n" + "=" * 70)
    print("AI DATA ANALYST")
    print("=" * 70)

    # 1. Generate SQL
    print("\n[1] Generating SQL...")

    sql = generate_sql(question)

    if not sql:
        return {
            "error": "Could not generate SQL."
        }

    print("\nGenerated SQL:")
    print(sql)

    # 2. Validate SQL
    print("\n[2] Validating SQL...")

    valid, message = validate_sql(sql)

    if not valid:

        print("SQL rejected:")
        print(message)

        return {
            "error": message,
            "sql": sql
        }

    print("SQL validation passed.")

    # 3. Execute SQL
    print("\n[3] Executing SQL...")

    result = execute_sql(sql)

    if "error" in result:

        print("Database error:")
        print(result["error"])

        return {
            "error": result["error"],
            "sql": sql
        }

    # 4. Display results
    print("\n[4] Query Results")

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

    question = input(
        "\nAsk your data question: "
    )

    run_data_question(question)