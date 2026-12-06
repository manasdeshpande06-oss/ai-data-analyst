
import os

import psycopg2
from dotenv import load_dotenv
from app.schema_inspector import get_connection


# Load environment variables
load_dotenv()

# Database configuration (kept for backward compatibility)
DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "database": "ai_analyst",
    "user": "ai_analyst_readonly",
    "password": os.getenv("DB_PASSWORD"),
}

if not DB_CONFIG["password"]:
    raise RuntimeError(
        "DB_PASSWORD is not set. Check your .env file."
    )


def _apply_rls_context(cursor, user_context):
    """Apply transaction-local PostgreSQL RLS user context settings."""
    if not user_context:
        cursor.execute("SELECT set_config('app.current_user_id', '', true), set_config('app.current_user_role', 'anonymous', true)")
        return
    uid = str(user_context.get("user_id") or "")
    role = str(user_context.get("role") or "user")
    cursor.execute(
        "SELECT set_config('app.current_user_id', %s, true), set_config('app.current_user_role', %s, true)",
        (uid, role),
    )


def execute_sql(sql, user_context=None):
    """
    Execute SQL after validation.
    Uses a pooled read-only PostgreSQL transaction with transaction-local RLS context.
    """

    connection = None

    try:
        connection = get_connection()

        with connection.cursor() as cursor:

            cursor.execute("SET LOCAL search_path TO public, uploaded")

            # Limit query execution time to 10 seconds
            cursor.execute("SET LOCAL statement_timeout = '10s'")
            _apply_rls_context(cursor, user_context)

            cursor.execute(sql)

            columns = [
                description[0]
                for description in cursor.description
            ]

            # Limit returned rows
            rows = cursor.fetchmany(1000)

        return {
            "columns": columns,
            "rows": rows
        }

    except Exception as e:

        return {
            "error": str(e)
        }

    finally:

        if connection:
            connection.close()


if __name__ == "__main__":

    test_sql = """
    SELECT COUNT(*) AS total_customers
    FROM customers;
    """

    result = execute_sql(test_sql)

    print("\nDATABASE RESULT")
    print("=" * 60)

    if "error" in result:

        print("ERROR:")
        print(result["error"])

    else:

        print("Columns:")
        print(result["columns"])

        print("\nRows:")

        for row in result["rows"]:
            print(row)


def validate_sql_against_database(sql, user_context=None):
    """
    Validate table and column references using PostgreSQL EXPLAIN.
    Does not execute the SELECT query.
    """

    connection = None

    try:
        connection = get_connection()

        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL search_path TO public, uploaded")
            cursor.execute("SET LOCAL statement_timeout = '10s'")
            _apply_rls_context(cursor, user_context)

            # EXPLAIN without ANALYZE plans the query; it does not run it.
            cursor.execute("EXPLAIN " + sql)

            cursor.fetchall()

        return True, "SQL passed database schema validation."

    except Exception as e:
        return False, f"Database validation failed: {e}"

    finally:
        if connection:
            connection.close()
