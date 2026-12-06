
import os
import psycopg2
from psycopg2 import sql
from dotenv import load_dotenv

load_dotenv()

SUPPORTED_SCHEMAS = ("public", "uploaded")

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "database": "ai_analyst",
    "user": "ai_analyst_readonly",
    "password": os.getenv("DB_PASSWORD")
}


def get_connection():

    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "DB_PASSWORD is not set. Check your .env file."
        )

    connection = psycopg2.connect(**DB_CONFIG)

    # Enforce read-only database access
    connection.set_session(readonly=True)

    return connection


def get_tables_with_schemas(cursor):
    cursor.execute("""
        SELECT table_schema, table_name
        FROM information_schema.tables
        WHERE table_schema IN ('public', 'uploaded')
        AND table_type = 'BASE TABLE'
        ORDER BY
            CASE WHEN table_schema = 'public' THEN 0 ELSE 1 END,
            table_name;
    """)

    return cursor.fetchall()


def get_tables(cursor):
    return [table_name for _, table_name in get_tables_with_schemas(cursor)]


def get_columns(cursor, table_name, table_schema="public"):
    cursor.execute("""
        SELECT
            column_name,
            data_type,
            is_nullable
        FROM information_schema.columns
        WHERE table_schema = %s
        AND table_name = %s
        ORDER BY ordinal_position;
    """, (table_schema, table_name))

    return cursor.fetchall()


def get_primary_keys(cursor, table_name, table_schema="public"):
    cursor.execute("""
        SELECT a.attname
        FROM pg_index i
        JOIN pg_class c
            ON c.oid = i.indrelid
        JOIN pg_namespace n
            ON n.oid = c.relnamespace
        JOIN pg_attribute a
            ON a.attrelid = i.indrelid
            AND a.attnum = ANY(i.indkey)
        WHERE n.nspname = %s
        AND c.relname = %s
        AND i.indisprimary
        ORDER BY array_position(i.indkey, a.attnum);
    """, (table_schema, table_name))

    return [row[0] for row in cursor.fetchall()]


def get_foreign_keys(cursor, table_name, table_schema="public"):
    cursor.execute("""
        SELECT
            child_column.attname AS column_name,
            parent_table.relname AS foreign_table,
            parent_column.attname AS foreign_column

        FROM pg_constraint constraint_info

        JOIN pg_class child_table
            ON child_table.oid = constraint_info.conrelid

        JOIN pg_namespace child_ns
            ON child_ns.oid = child_table.relnamespace

        JOIN pg_class parent_table
            ON parent_table.oid = constraint_info.confrelid

        JOIN LATERAL unnest(constraint_info.conkey)
            WITH ORDINALITY AS child_key(attnum, position)
            ON TRUE

        JOIN LATERAL unnest(constraint_info.confkey)
            WITH ORDINALITY AS parent_key(attnum, position)
            ON parent_key.position = child_key.position

        JOIN pg_attribute child_column
            ON child_column.attrelid = child_table.oid
            AND child_column.attnum = child_key.attnum

        JOIN pg_attribute parent_column
            ON parent_column.attrelid = parent_table.oid
            AND parent_column.attnum = parent_key.attnum

        WHERE constraint_info.contype = 'f'
        AND child_ns.nspname = %s
        AND child_table.relname = %s

        ORDER BY constraint_info.conname;
    """, (table_schema, table_name))

    return cursor.fetchall()


def get_row_count(cursor, table_name, table_schema="public"):
    cursor.execute(
        sql.SQL("SELECT COUNT(*) FROM {};").format(
            sql.Identifier(table_schema, table_name)
        )
    )

    return cursor.fetchone()[0]


def inspect_database():

    connection = get_connection()
    cursor = connection.cursor()

    schema = {}

    tables = get_tables_with_schemas(cursor)

    for table_schema, table in tables:

        columns = get_columns(cursor, table, table_schema=table_schema)
        primary_keys = get_primary_keys(cursor, table, table_schema=table_schema)
        foreign_keys = get_foreign_keys(cursor, table, table_schema=table_schema)
        row_count = get_row_count(cursor, table, table_schema=table_schema)

        schema[table] = {
            "schema": table_schema,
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