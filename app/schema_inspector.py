import psycopg2

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "database": "ai_analyst",
    "user": "postgres",
    "password": "user",
}


def get_connection():
    return psycopg2.connect(**DB_CONFIG)


def get_tables(cursor):
    cursor.execute("""
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public'
        AND table_type = 'BASE TABLE'
        ORDER BY table_name;
    """)

    return [row[0] for row in cursor.fetchall()]


def get_columns(cursor, table_name):
    cursor.execute("""
        SELECT
            column_name,
            data_type,
            is_nullable
        FROM information_schema.columns
        WHERE table_schema = 'public'
        AND table_name = %s
        ORDER BY ordinal_position;
    """, (table_name,))

    return cursor.fetchall()


def get_primary_keys(cursor, table_name):
    cursor.execute("""
        SELECT column_name
        FROM information_schema.key_column_usage
        WHERE table_schema = 'public'
        AND table_name = %s
        AND constraint_name IN (
            SELECT constraint_name
            FROM information_schema.table_constraints
            WHERE table_schema = 'public'
            AND table_name = %s
            AND constraint_type = 'PRIMARY KEY'
        )
        ORDER BY ordinal_position;
    """, (table_name, table_name))

    return [row[0] for row in cursor.fetchall()]


def get_foreign_keys(cursor, table_name):
    cursor.execute("""
        SELECT
            kcu.column_name,
            ccu.table_name AS foreign_table,
            ccu.column_name AS foreign_column
        FROM information_schema.key_column_usage AS kcu

        JOIN information_schema.constraint_column_usage AS ccu
            ON kcu.constraint_name = ccu.constraint_name
            AND kcu.table_schema = ccu.table_schema

        JOIN information_schema.table_constraints AS tc
            ON kcu.constraint_name = tc.constraint_name
            AND kcu.table_schema = tc.table_schema

        WHERE tc.constraint_type = 'FOREIGN KEY'
        AND kcu.table_schema = 'public'
        AND kcu.table_name = %s;
    """, (table_name,))

    return cursor.fetchall()


def get_row_count(cursor, table_name):
    cursor.execute(
        f'SELECT COUNT(*) FROM "{table_name}";'
    )

    return cursor.fetchone()[0]


def inspect_database():

    connection = get_connection()
    cursor = connection.cursor()

    schema = {}

    tables = get_tables(cursor)

    for table in tables:

        columns = get_columns(cursor, table)
        primary_keys = get_primary_keys(cursor, table)
        foreign_keys = get_foreign_keys(cursor, table)
        row_count = get_row_count(cursor, table)

        schema[table] = {
            "columns": [
                {
                    "name": column_name,
                    "type": data_type,
                    "nullable": nullable == "YES"
                }
                for column_name, data_type, nullable in columns
            ],

            "primary_keys": primary_keys,

            "foreign_keys": [
                {
                    "column": column,
                    "references_table": foreign_table,
                    "references_column": foreign_column
                }
                for column, foreign_table, foreign_column in foreign_keys
            ],

            "row_count": row_count
        }

    cursor.close()
    connection.close()

    return schema


def print_schema(schema):

    print("\n" + "=" * 70)
    print("STRUCTURED DATABASE SCHEMA")
    print("=" * 70)

    for table, info in schema.items():

        print(f"\nTABLE: {table}")
        print("-" * 50)

        print(f"Rows: {info['row_count']}")

        print("\nColumns:")

        for column in info["columns"]:

            nullable = "YES" if column["nullable"] else "NO"

            print(
                f"  {column['name']:<20}"
                f"{column['type']:<15}"
                f"nullable={nullable}"
            )

        print("\nPrimary Keys:")

        if info["primary_keys"]:
            for key in info["primary_keys"]:
                print(f"  {key}")
        else:
            print("  None")

        print("\nForeign Keys:")

        if info["foreign_keys"]:

            for fk in info["foreign_keys"]:
                print(
                    f"  {fk['column']} "
                    f"→ {fk['references_table']}."
                    f"{fk['references_column']}"
                )

        else:
            print("  None")


if __name__ == "__main__":

    schema = inspect_database()

    print_schema(schema)