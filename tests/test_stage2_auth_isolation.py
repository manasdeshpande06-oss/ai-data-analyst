"""Stage 2 tests for authentication, CSRF, multi-user RLS isolation, and SQL templates."""

import os
import sys
import unittest
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

from app.auth import get_auth_connection, hash_password, verify_password  # noqa: E402
from app.main import app  # noqa: E402
from app.schema_inspector import get_connection, invalidate_schema_cache  # noqa: E402
from app.sql_templates import try_generate_uploaded_sql_fast  # noqa: E402
from app.sql_validator import validate_sql  # noqa: E402


class TestSQLTemplatesAndValidator(unittest.TestCase):
    def setUp(self):
        self.emp_schema = {
            "uploaded_u_deadbeef_indian_employees": {
                "schema": "uploaded",
                "columns": [
                    {"name": "employee_id", "type": "integer"},
                    {"name": "employee_name", "type": "text"},
                    {"name": "department", "type": "text"},
                    {"name": "city", "type": "text"},
                    {"name": "monthly_salary_inr", "type": "integer"},
                ],
            }
        }

    def test_fast_templates_generate_valid_sql(self):
        sql1 = try_generate_uploaded_sql_fast(
            "What is the average monthly salary inr?",
            self.emp_schema,
        )
        self.assertIsNotNone(sql1)
        self.assertIn("AVG(", sql1)
        ok1, _ = validate_sql(
            sql1,
            allowed_tables={"uploaded_u_deadbeef_indian_employees"},
        )
        self.assertTrue(ok1)

        sql2 = try_generate_uploaded_sql_fast(
            "Which department has the highest average monthly salary inr?",
            self.emp_schema,
        )
        self.assertIsNotNone(sql2)
        self.assertIn("GROUP BY", sql2)
        self.assertIn("LIMIT 1", sql2)
        ok2, _ = validate_sql(
            sql2,
            allowed_tables={"uploaded_u_deadbeef_indian_employees"},
        )
        self.assertTrue(ok2)

    def test_fast_templates_fallback_on_filters(self):
        sql = try_generate_uploaded_sql_fast(
            "List employees in Bengaluru with monthly_salary_inr above 100000",
            self.emp_schema,
        )
        self.assertIsNone(sql)

    def test_validator_blocks_app_auth_and_foreign_tables(self):
        ok_auth, msg_auth = validate_sql("SELECT * FROM app_auth.users")
        self.assertFalse(ok_auth)
        self.assertIn("app_auth", msg_auth)

        ok_foreign, msg_foreign = validate_sql(
            'SELECT * FROM "uploaded"."uploaded_u_other_secret"',
            allowed_tables={"uploaded_u_mine_sales"},
        )
        self.assertFalse(ok_foreign)
        self.assertIn("not authorized", msg_foreign.lower())


class TestPasswordHashing(unittest.TestCase):
    def test_scrypt_hash_and_verify(self):
        digest = hash_password("SecurePass123!")
        self.assertTrue(digest.startswith("scrypt$"))
        self.assertTrue(verify_password("SecurePass123!", digest))
        self.assertFalse(verify_password("WrongPass123!", digest))


class TestStage2MultiUserLivePostgreSQL(unittest.TestCase):
    """End-to-end multi-user auth and RLS verification against PostgreSQL."""

    @classmethod
    def setUpClass(cls):
        if not os.getenv("DB_PASSWORD") or not os.getenv("DB_INGEST_PASSWORD"):
            raise unittest.SkipTest("Database passwords not configured.")
        try:
            conn = get_auth_connection()
            conn.close()
        except Exception as exc:
            raise unittest.SkipTest(f"PostgreSQL unavailable in sandbox: {exc}")

    def setUp(self):
        self.created_user_ids = []
        self.created_tables = []

    def tearDown(self):
        if self.created_tables or self.created_user_ids:
            conn = get_auth_connection()
            try:
                with conn.cursor() as cur:
                    for table in self.created_tables:
                        cur.execute(f'DROP TABLE IF EXISTS uploaded."{table}" CASCADE;')
                    for uid in self.created_user_ids:
                        cur.execute("DELETE FROM app_auth.users WHERE id = %s;", (uid,))
                conn.commit()
                invalidate_schema_cache()
            finally:
                conn.close()

    def test_unauthenticated_endpoints_rejected(self):
        client = TestClient(app)
        for method, path, kwargs in [
            ("GET", "/auth/me", {}),
            ("GET", "/dashboard/datasets", {}),
            ("GET", "/dashboard/dataset-overview", {}),
            ("GET", "/dashboard/dataset-insights", {}),
            ("GET", "/uploaded-tables", {}),
            ("GET", "/system/info", {}),
            ("POST", "/query", {"json": {"question": "How many orders?"}}),
            ("POST", "/query/stream", {"json": {"question": "How many orders?"}}),
            ("POST", "/upload-csv", {"files": {"file": ("a.csv", b"a,b\n1,2\n", "text/csv")}}),
        ]:
            res = getattr(client, method.lower())(path, **kwargs)
            self.assertEqual(res.status_code, 401, f"{method} {path} returned {res.status_code}")

    def test_two_user_registration_isolation_rls_and_logout(self):
        tag = uuid.uuid4().hex[:8]
        email_a = f"usera_{tag}@example.com"
        email_b = f"userb_{tag}@example.com"

        client_a = TestClient(app, base_url="https://testserver")
        client_b = TestClient(app, base_url="https://testserver")

        # Validation checks
        bad_pw = client_a.post(
            "/auth/register",
            json={
                "name": "Alice",
                "email": email_a,
                "password": "short",
                "confirm_password": "short",
            },
        )
        self.assertIn(bad_pw.status_code, (400, 422))

        # Register User A & User B
        reg_a = client_a.post(
            "/auth/register",
            json={
                "name": "Alice Test",
                "email": email_a,
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
        )
        self.assertEqual(reg_a.status_code, 201)
        body_a = reg_a.json()
        self.assertNotIn("password_hash", str(body_a))
        user_a_id = body_a["user"]["user_id"]
        csrf_a = body_a["user"]["csrf_token"]
        self.created_user_ids.append(user_a_id)

        # Duplicate email rejected
        dup_a = client_b.post(
            "/auth/register",
            json={
                "name": "Dup",
                "email": email_a.upper(),
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
        )
        self.assertEqual(dup_a.status_code, 409)

        reg_b = client_b.post(
            "/auth/register",
            json={
                "name": "Bob Test",
                "email": email_b,
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
        )
        self.assertEqual(reg_b.status_code, 201)
        body_b = reg_b.json()
        user_b_id = body_b["user"]["user_id"]
        csrf_b = body_b["user"]["csrf_token"]
        self.created_user_ids.append(user_b_id)

        # CSRF required on mutations
        no_csrf = client_a.post(
            "/upload-csv",
            files={"file": ("sales.csv", b"region,amount\nNorth,100\n", "text/csv")},
        )
        self.assertEqual(no_csrf.status_code, 403)

        # Same filename uploaded independently by both users without collision
        up_a = client_a.post(
            "/upload-csv",
            headers={"X-CSRF-Token": csrf_a},
            files={"file": ("sales.csv", b"region,amount\nNorth,100\nSouth,200\n", "text/csv")},
        )
        self.assertEqual(up_a.status_code, 200)
        ds_a = up_a.json()
        self.created_tables.append(ds_a["table_name"])

        up_b = client_b.post(
            "/upload-csv",
            headers={"X-CSRF-Token": csrf_b},
            files={"file": ("sales.csv", b"region,amount\nWest,999\n", "text/csv")},
        )
        self.assertEqual(up_b.status_code, 200)
        ds_b = up_b.json()
        self.created_tables.append(ds_b["table_name"])

        self.assertNotEqual(ds_a["table_name"], ds_b["table_name"])
        self.assertNotEqual(ds_a["dataset_id"], ds_b["dataset_id"])

        # Dataset list isolation (no cross-user datasets and no legacy Indian Employees)
        list_a = client_a.get("/dashboard/datasets").json()["datasets"]
        ids_a = {d["id"] for d in list_a}
        names_a = {d["name"] for d in list_a}
        self.assertIn(ds_a["dataset_id"], ids_a)
        self.assertIn("ecommerce", ids_a)
        self.assertNotIn(ds_b["dataset_id"], ids_a)
        self.assertNotIn("Indian Employees", names_a)

        list_b = client_b.get("/dashboard/datasets").json()["datasets"]
        ids_b = {d["id"] for d in list_b}
        self.assertIn(ds_b["dataset_id"], ids_b)
        self.assertNotIn(ds_a["dataset_id"], ids_b)

        # Cross-user authorization check on dashboard + query
        for path, method, kwargs in [
            (f"/dashboard/dataset-overview?dataset={ds_a['dataset_id']}", "GET", {}),
            (f"/dashboard/dataset-insights?dataset={ds_a['dataset_id']}", "GET", {}),
            (
                "/query",
                "POST",
                {
                    "headers": {"X-CSRF-Token": csrf_b},
                    "json": {"question": "What is the total amount?", "dataset": ds_a["dataset_id"]},
                },
            ),
            (
                "/query/stream",
                "POST",
                {
                    "headers": {"X-CSRF-Token": csrf_b},
                    "json": {"question": "What is the total amount?", "dataset": ds_a["dataset_id"]},
                },
            ),
        ]:
            resp = getattr(client_b, method.lower())(path, **kwargs)
            self.assertEqual(resp.status_code, 403, f"Expected 403 for User B on {path}, got {resp.status_code}")

        # Probing physical table name directly is also rejected (404)
        probe = client_b.get(f"/dashboard/dataset-overview?dataset={ds_a['table_name']}")
        self.assertEqual(probe.status_code, 404)

        # Direct PostgreSQL RLS check on ai_analyst_readonly
        ro_conn = get_connection()
        try:
            with ro_conn.cursor() as cur:
                cur.execute("SELECT set_config('app.current_user_id', %s, true), set_config('app.current_user_role', 'user', true)", (user_b_id,))
                cur.execute(f'SELECT COUNT(*) FROM uploaded."{ds_a["table_name"]}"')
                self.assertEqual(cur.fetchone()[0], 0)
            ro_conn.rollback()
            with ro_conn.cursor() as cur:
                cur.execute("SELECT set_config('app.current_user_id', %s, true), set_config('app.current_user_role', 'user', true)", (user_a_id,))
                cur.execute(f'SELECT COUNT(*) FROM uploaded."{ds_a["table_name"]}"')
                self.assertEqual(cur.fetchone()[0], 2)
            ro_conn.rollback()
        finally:
            ro_conn.close()

        # User B's own query returns ONLY User B's data
        q_b = client_b.post(
            "/query",
            headers={"X-CSRF-Token": csrf_b},
            json={"question": "What is the total amount?", "dataset": ds_b["dataset_id"]},
        )
        self.assertEqual(q_b.status_code, 200)
        self.assertEqual(q_b.json()["result"]["rows"][0][0], 999)

        # Logout revokes session immediately
        out_a = client_a.post("/auth/logout", headers={"X-CSRF-Token": csrf_a})
        self.assertEqual(out_a.status_code, 200)
        me_after = client_a.get("/auth/me")
        self.assertEqual(me_after.status_code, 401)


if __name__ == "__main__":
    unittest.main()
