"""Phase 5A unit tests: env-based PostgreSQL config, SSL/timeout, and stale pool recovery."""

import importlib
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import psycopg2

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _clear_db_env_patch(extra=None):
    cleaned = {
        "DB_HOST": "",
        "DB_PORT": "",
        "DB_NAME": "",
        "DB_READONLY_USER": "",
        "DB_INGEST_USER": "",
        "DB_SSLMODE": "",
        "PGSSLMODE": "",
        "DB_CONNECT_TIMEOUT": "",
        "DB_PASSWORD": "test-ro-password",
        "DB_INGEST_PASSWORD": "test-ingest-password",
    }
    if extra:
        cleaned.update(extra)
    return patch.dict(os.environ, cleaned, clear=False)


class TestEnvBasedDBConfig(unittest.TestCase):
    def test_local_defaults_preserved_when_unset(self):
        from app import auth, csv_importer, schema_inspector, sql_executor

        with patch("dotenv.load_dotenv"), patch("app.schema_inspector.load_dotenv"), patch("app.auth.load_dotenv"), patch("app.csv_importer.load_dotenv"):
            with _clear_db_env_patch():
                ro = schema_inspector.get_readonly_db_config()
                self.assertEqual(ro["host"], "localhost")
                self.assertEqual(ro["port"], 5432)
                self.assertEqual(ro["database"], "ai_analyst")
                self.assertEqual(ro["user"], "ai_analyst_readonly")
                self.assertEqual(ro["password"], "test-ro-password")
                self.assertEqual(ro["connect_timeout"], 10)
                self.assertNotIn("sslmode", ro)

                importlib.reload(sql_executor)
                self.assertEqual(sql_executor.DB_CONFIG, ro)

                auth_cfg = auth.get_auth_db_config()
                self.assertEqual(auth_cfg["host"], "localhost")
                self.assertEqual(auth_cfg["port"], "5432")
                self.assertEqual(auth_cfg["dbname"], "ai_analyst")
                self.assertEqual(auth_cfg["user"], "ai_analyst_ingest")
                self.assertEqual(auth_cfg["connect_timeout"], 10)
                self.assertNotIn("sslmode", auth_cfg)

                ing_cfg = csv_importer._get_ingest_db_config()
                self.assertEqual(ing_cfg["host"], "localhost")
                self.assertEqual(ing_cfg["port"], 5432)
                self.assertEqual(ing_cfg["database"], "ai_analyst")
                self.assertEqual(ing_cfg["user"], "ai_analyst_ingest")
                self.assertEqual(ing_cfg["connect_timeout"], 10)
                self.assertNotIn("sslmode", ing_cfg)

    def test_remote_managed_postgres_env_and_ssl_defaults(self):
        from app import auth, csv_importer, schema_inspector, sql_executor

        env_overrides = {
            "DB_HOST": "ep-cool-lake-1234.us-east-2.aws.neon.tech",
            "DB_PORT": "5433",
            "DB_NAME": "neondb",
            "DB_READONLY_USER": "datrix_ro",
            "DB_INGEST_USER": "datrix_ingest",
            "DB_CONNECT_TIMEOUT": "15",
        }
        with patch("dotenv.load_dotenv"), patch("app.schema_inspector.load_dotenv"), patch("app.auth.load_dotenv"), patch("app.csv_importer.load_dotenv"):
            with _clear_db_env_patch(env_overrides):
                ro = schema_inspector.get_readonly_db_config()
                self.assertEqual(ro["host"], "ep-cool-lake-1234.us-east-2.aws.neon.tech")
                self.assertEqual(ro["port"], 5433)
                self.assertEqual(ro["database"], "neondb")
                self.assertEqual(ro["user"], "datrix_ro")
                self.assertEqual(ro["sslmode"], "require")
                self.assertEqual(ro["connect_timeout"], 15)

                importlib.reload(sql_executor)
                self.assertEqual(sql_executor.DB_CONFIG, ro)

                auth_cfg = auth.get_auth_db_config()
                self.assertEqual(auth_cfg["host"], "ep-cool-lake-1234.us-east-2.aws.neon.tech")
                self.assertEqual(auth_cfg["port"], "5433")
                self.assertEqual(auth_cfg["dbname"], "neondb")
                self.assertEqual(auth_cfg["user"], "datrix_ingest")
                self.assertEqual(auth_cfg["sslmode"], "require")
                self.assertEqual(auth_cfg["connect_timeout"], 15)

                ing_cfg = csv_importer._get_ingest_db_config()
                self.assertEqual(ing_cfg["sslmode"], "require")
                self.assertEqual(ing_cfg["connect_timeout"], 15)

    def test_explicit_sslmode_and_timeout_guards(self):
        from app import schema_inspector

        with patch("app.schema_inspector.load_dotenv"):
            with _clear_db_env_patch({
                "DB_HOST": "db.example.com",
                "DB_SSLMODE": "verify-full",
                "PGSSLMODE": "prefer",
                "DB_CONNECT_TIMEOUT": "not-an-int",
            }):
                cfg = schema_inspector.get_readonly_db_config()
                self.assertEqual(cfg["sslmode"], "verify-full")
                self.assertEqual(cfg["connect_timeout"], 10)

            with _clear_db_env_patch({
                "DB_HOST": "localhost",
                "PGSSLMODE": "prefer",
                "DB_CONNECT_TIMEOUT": "0",
            }):
                cfg_pg = schema_inspector.get_readonly_db_config()
                self.assertEqual(cfg_pg["sslmode"], "prefer")
                self.assertEqual(cfg_pg["connect_timeout"], 1)


class TestStalePoolRecovery(unittest.TestCase):
    def test_discards_closed_and_stale_connections_before_returning_healthy(self):
        from app import schema_inspector

        closed_conn = MagicMock()
        closed_conn.closed = 1

        stale_conn = MagicMock()
        stale_conn.closed = 0
        stale_conn.rollback.side_effect = psycopg2.OperationalError("SSL SYSCALL error: EOF detected")

        healthy_conn = MagicMock()
        healthy_conn.closed = 0
        cur_cm = MagicMock()
        healthy_conn.cursor.return_value = cur_cm

        fake_pool = MagicMock()
        fake_pool.maxconn = 4
        fake_pool.getconn.side_effect = [closed_conn, stale_conn, healthy_conn]

        with patch("app.schema_inspector._get_pool", return_value=fake_pool):
            wrapped = schema_inspector.get_connection()

        self.assertEqual(fake_pool.getconn.call_count, 3)
        self.assertEqual(fake_pool.putconn.call_count, 2)
        fake_pool.putconn.assert_any_call(closed_conn, close=True)
        fake_pool.putconn.assert_any_call(stale_conn, close=True)
        healthy_conn.set_session.assert_not_called()
        cur_cm.__enter__.return_value.execute.assert_any_call("SELECT 1")
        cur_cm.__enter__.return_value.execute.assert_any_call("SET TRANSACTION READ ONLY")
        self.assertEqual(healthy_conn.rollback.call_count, 2)

        wrapped.close()
        fake_pool.putconn.assert_called_with(healthy_conn, close=False)

    def test_broken_connection_on_close_is_closed_in_pool(self):
        from app import schema_inspector

        conn = MagicMock()
        conn.closed = 0
        conn.rollback.side_effect = psycopg2.InterfaceError("connection already closed")

        fake_pool = MagicMock()
        wrapper = schema_inspector._PooledConnectionWrapper(fake_pool, conn)
        wrapper.close()

        fake_pool.putconn.assert_called_once_with(conn, close=True)

    def test_exhausted_stale_retries_raises_operational_error(self):
        from app import schema_inspector

        stale_conn = MagicMock()
        stale_conn.closed = 0
        stale_conn.rollback.side_effect = psycopg2.OperationalError("server closed the connection unexpectedly")

        fake_pool = MagicMock()
        fake_pool.maxconn = 2
        fake_pool.getconn.return_value = stale_conn

        with patch("app.schema_inspector._get_pool", return_value=fake_pool):
            with self.assertRaises(psycopg2.OperationalError):
                schema_inspector.get_connection()

        self.assertEqual(fake_pool.getconn.call_count, 3)


if __name__ == "__main__":
    unittest.main()

