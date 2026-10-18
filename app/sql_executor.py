import psycopg2


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "database": "ai_analyst",
    "user": "postgres",
    "password": "user"
}


def execute_sql(sql):
    """
    Execute a validated read-only SQL query
    and return column names + rows.
    """

    connection = None

    try:
        connection = psycopg2.connect(
            **DB_CONFIG
        )

        # Open a cursor
        cursor = connection.cursor()

        # Execute query
        cursor.execute(sql)

        # Get column names
        columns = [
            description[0]
            for description in cursor.description
        ]

        # Get rows
        rows = cursor.fetchall()

        cursor.close()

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