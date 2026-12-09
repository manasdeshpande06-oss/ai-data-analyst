import logging
import os
import threading
import time
from collections import defaultdict
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from psycopg2 import pool as pg_pool
from psycopg2 import sql

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_APP_DIR = Path(__file__).resolve().parent


def _load_env_files():
    load_dotenv(_PROJECT_ROOT / ".env", override=False)
    load_dotenv(_APP_DIR / ".env", override=False)


_load_env_files()

SUPPORTED_SCHEMAS = ("public", "uploaded")
SCHEMA_CACHE_TTL_SECONDS = 60.0
DEFAULT_DB_CONNECT_TIMEOUT = 10
DEFAULT_DB_POOL_MINCONN = 1
DEFAULT_DB_POOL_MAXCONN = 8


def _parse_int_env(name: str, default: int, minimum: int = 0) -> int:
    """Parse an integer env var safely with default fallback and lower-bound clamp."""
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def resolve_db_sslmode(host: str) -> str | None:
    """Resolve PostgreSQL sslmode from env, enforcing SSL by default for remote hosts."""
    explicit = (os.getenv("DB_SSLMODE") or os.getenv("PGSSLMODE") or "").strip()
    if explicit:
        return explicit
    normalized_host = (host or "").strip().lower()
    if normalized_host in {"", "localhost", "127.0.0.1", "::1"} or normalized_host.startswith("/"):
        return None
    return "require"


def get_db_connect_timeout() -> int:
    """Resolve PostgreSQL connection timeout in seconds from DB_CONNECT_TIMEOUT."""
    return _parse_int_env("DB_CONNECT_TIMEOUT", DEFAULT_DB_CONNECT_TIMEOUT, minimum=1)


def get_db_pool_bounds() -> tuple[int, int]:
    """Resolve read-only connection pool bounds from DB_POOL_MINCONN and DB_POOL_MAXCONN."""
    _load_env_files()
    maxconn = _parse_int_env("DB_POOL_MAXCONN", DEFAULT_DB_POOL_MAXCONN, minimum=1)
    minconn = _parse_int_env("DB_POOL_MINCONN", DEFAULT_DB_POOL_MINCONN, minimum=0)
    return min(minconn, maxconn), maxconn


def get_readonly_db_config() -> dict:
    """Build read-only PostgreSQL connection config from environment variables."""
    _load_env_files()
    host = (os.getenv("DB_HOST") or "").strip() or "localhost"
    port_raw = (os.getenv("DB_PORT") or "").strip() or "5432"
    config = {
        "host": host,
        "port": int(port_raw),
        "database": (os.getenv("DB_NAME") or "").strip() or "ai_analyst",
        "user": (os.getenv("DB_READONLY_USER") or "").strip() or "ai_analyst_readonly",
        "password": os.getenv("DB_PASSWORD"),
        "connect_timeout": get_db_connect_timeout(),
    }
    sslmode = resolve_db_sslmode(host)
    if sslmode:
        config["sslmode"] = sslmode
    return config


DB_CONFIG = get_readonly_db_config()

_POOL_LOCK = threading.Lock()
_READONLY_POOL = None

_SCHEMA_CACHE_LOCK = threading.Lock()
_SCHEMA_CACHE_DATA = None
_SCHEMA_CACHE_TS = 0.0


class _PooledConnectionWrapper:
    """Wrap a pooled psycopg2 connection so .close() returns it cleanly."""

    def __init__(self, conn_pool, conn):
        self._pool = conn_pool
        self._conn = conn
        self._closed = False

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def close(self):
        if self._closed or self._conn is None:
            return
        self._closed = True
        broken = bool(self._conn.closed)
        try:
            if not broken:
                self._conn.rollback()
        except Exception:
            broken = True
        try:
            self._pool.putconn(self._conn, close=broken or bool(self._conn.closed))
        except Exception:
            pass
        self._conn = None

    def __del__(self):
        self.close()


def _get_pool():
    global _READONLY_POOL
    if _READONLY_POOL is not None:
        return _READONLY_POOL

    with _POOL_LOCK:
        if _READONLY_POOL is None:
            config = get_readonly_db_config()
            if not config.get("password"):
                raise RuntimeError(
                    "DB_PASSWORD is not set. Check your .env file."
                )
            minconn, maxconn = get_db_pool_bounds()
            _READONLY_POOL = pg_pool.ThreadedConnectionPool(
                minconn=minconn,
                maxconn=maxconn,
                **config,
            )
    return _READONLY_POOL


def _prepare_readonly_connection(conn) -> None:
    """Verify pooled connection liveness, reset state, and start a read-only transaction."""
    if getattr(conn, "autocommit", False) is True:
        conn.autocommit = False
    conn.rollback()
    with conn.cursor() as cursor:
        cursor.execute("SELECT 1")
    conn.rollback()
    with conn.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")


def get_connection():
    """Obtain a live, strictly read-only PostgreSQL connection from the pool."""
    conn_pool = None
    for pool_attempt in range(2):
        try:
            conn_pool = _get_pool()
            break
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as exc:
            if pool_attempt == 1:
                raise
            logger.warning("Read-only DB pool init failed (%s), retrying once", type(exc).__name__)
            time.sleep(0.25)

    max_attempts = max(2, getattr(conn_pool, "maxconn", 8) + 1)
    last_exc = None

    for attempt in range(max_attempts):
        try:
            conn = conn_pool.getconn()
        except pg_pool.PoolError as exc:
            last_exc = exc
            if attempt == max_attempts - 1:
                raise psycopg2.OperationalError(
                    "Database connection pool is busy. Please try again shortly."
                ) from exc
            time.sleep(min(0.2, 0.04 * (attempt + 1)))
            continue

        if conn.closed:
            try:
                conn_pool.putconn(conn, close=True)
            except Exception:
                pass
            continue

        try:
            _prepare_readonly_connection(conn)
            return _PooledConnectionWrapper(conn_pool, conn)
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as exc:
            last_exc = exc
            try:
                conn_pool.putconn(conn, close=True)
            except Exception:
                pass
            if attempt == max_attempts - 1:
                raise
            time.sleep(0.1)
        except Exception:
            try:
                conn_pool.putconn(conn, close=True)
            except Exception:
                pass
            raise

    if last_exc is not None:
        raise last_exc
    raise psycopg2.OperationalError(
        "Unable to obtain an active read-only PostgreSQL connection from pool."
    )


def invalidate_schema_cache():
    """Clear cached database schema metadata after table creation or changes."""
    global _SCHEMA_CACHE_DATA, _SCHEMA_CACHE_TS
    with _SCHEMA_CACHE_LOCK:
        _SCHEMA_CACHE_DATA = None
        _SCHEMA_CACHE_TS = 0.0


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


def _inspect_database_uncached():
    """Fetch schema metadata for public and uploaded tables in bulk queries."""
    connection = get_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("SET LOCAL statement_timeout = '10s'")
        tables = get_tables_with_schemas(cursor)
        if not tables:
            return {}

        # Bulk query 1: all columns for accessible tables
        cursor.execute("""
            SELECT table_schema, table_name, column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema IN ('public', 'uploaded')
            ORDER BY table_schema, table_name, ordinal_position;
        """)
        cols_by_table = defaultdict(list)
        for t_schema, t_name, col_name, data_type, is_nullable in cursor.fetchall():
            cols_by_table[(t_schema, t_name)].append({
                "name": col_name,
                "type": data_type,
                "nullable": is_nullable == "YES",
            })

        # Bulk query 2: all primary keys
        cursor.execute("""
            SELECT n.nspname, c.relname, a.attname
            FROM pg_index i
            JOIN pg_class c ON c.oid = i.indrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
            WHERE n.nspname IN ('public', 'uploaded')
            AND i.indisprimary
            ORDER BY n.nspname, c.relname, array_position(i.indkey, a.attnum);
        """)
        pks_by_table = defaultdict(list)
        for t_schema, t_name, col_name in cursor.fetchall():
            pks_by_table[(t_schema, t_name)].append(col_name)

        # Bulk query 3: all foreign keys
        cursor.execute("""
            SELECT
                child_ns.nspname,
                child_table.relname,
                child_column.attname AS column_name,
                parent_table.relname AS foreign_table,
                parent_column.attname AS foreign_column
            FROM pg_constraint constraint_info
            JOIN pg_class child_table ON child_table.oid = constraint_info.conrelid
            JOIN pg_namespace child_ns ON child_ns.oid = child_table.relnamespace
            JOIN pg_class parent_table ON parent_table.oid = constraint_info.confrelid
            JOIN LATERAL unnest(constraint_info.conkey) WITH ORDINALITY AS child_key(attnum, position) ON TRUE
            JOIN LATERAL unnest(constraint_info.confkey) WITH ORDINALITY AS parent_key(attnum, position)
                ON parent_key.position = child_key.position
            JOIN pg_attribute child_column
                ON child_column.attrelid = child_table.oid
                AND child_column.attnum = child_key.attnum
            JOIN pg_attribute parent_column
                ON parent_column.attrelid = parent_table.oid
                AND parent_column.attnum = parent_key.attnum
            WHERE constraint_info.contype = 'f'
            AND child_ns.nspname IN ('public', 'uploaded')
            ORDER BY child_ns.nspname, child_table.relname, constraint_info.conname;
        """)
        fks_by_table = defaultdict(list)
        for t_schema, t_name, col, f_table, f_col in cursor.fetchall():
            fks_by_table[(t_schema, t_name)].append({
                "column": col,
                "references_table": f_table,
                "references_column": f_col,
            })

        # Bulk query 4: exact row counts via UNION ALL for public tables (uploaded tables are RLS-protected)
        count_parts = [
            sql.SQL("SELECT {} AS t_schema, {} AS t_name, COUNT(*) AS cnt FROM {}").format(
                sql.Literal(t_schema),
                sql.Literal(t_name),
                sql.Identifier(t_schema, t_name),
            )
            for t_schema, t_name in tables
            if t_schema == "public"
        ]
        counts_by_table = {}
        if count_parts:
            cursor.execute(sql.SQL(" UNION ALL ").join(count_parts))
            for t_schema, t_name, cnt in cursor.fetchall():
                counts_by_table[(t_schema, t_name)] = int(cnt)

        schema = {}
        for t_schema, t_name in tables:
            key = (t_schema, t_name)
            schema[t_name] = {
                "schema": t_schema,
                "columns": cols_by_table.get(key, []),
                "primary_keys": pks_by_table.get(key, []),
                "foreign_keys": fks_by_table.get(key, []),
                "row_count": counts_by_table.get(key, 0),
            }

        return schema
    finally:
        cursor.close()
        connection.close()


def inspect_database(use_cache=True):
    """Return structured database schema, reusing cached metadata when fresh."""
    global _SCHEMA_CACHE_DATA, _SCHEMA_CACHE_TS

    if use_cache:
        now = time.monotonic()
        with _SCHEMA_CACHE_LOCK:
            if (
                _SCHEMA_CACHE_DATA is not None
                and (now - _SCHEMA_CACHE_TS) < SCHEMA_CACHE_TTL_SECONDS
            ):
                return _SCHEMA_CACHE_DATA

    schema = _inspect_database_uncached()

    with _SCHEMA_CACHE_LOCK:
        _SCHEMA_CACHE_DATA = schema
        _SCHEMA_CACHE_TS = time.monotonic()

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
