"""Tests for Recruiter Demo Mode, demo dataset delete/restore, and isolation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import app.auth as auth
import app.datasets_store as datasets_store
from app.main import app


class _StatefulDemoDB:
    """In-memory stateful simulation of app_auth tables for isolated end-to-end API tests."""

    def __init__(self):
        self.users: dict[str, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.datasets: dict[str, dict] = {
            datasets_store.DEMO_DATASET_ID: {
                "dataset_id": datasets_store.DEMO_DATASET_ID,
                "owner_user_id": None,
                "display_name": "Original E-Commerce Database",
                "physical_table_name": "ecommerce",
                "physical_schema": "public",
                "original_filename": None,
                "row_count": 7095,
                "column_count": 0,
                "dataset_type": "demo",
                "status": "active",
                "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            }
        }
        self.demo_access: dict[str, dict] = {}
        self.dropped_tables: list[tuple[str, str]] = []

    def add_user(self, user_id: str, name: str, email: str, password: str, role: str = "user"):
        self.users[user_id] = {
            "id": user_id,
            "name": name,
            "email": email.lower(),
            "password_hash": auth.hash_password(password),
            "role": role,
            "is_active": True,
            "created_at": datetime(2026, 1, 2, tzinfo=timezone.utc),
        }

    def add_uploaded_dataset(self, dataset_id: str, owner_user_id: str, display_name: str, phys_table: str):
        self.datasets[dataset_id] = {
            "dataset_id": dataset_id,
            "owner_user_id": owner_user_id,
            "display_name": display_name,
            "physical_table_name": phys_table,
            "physical_schema": "uploaded",
            "original_filename": f"{display_name}.csv",
            "row_count": 25,
            "column_count": 4,
            "dataset_type": "uploaded",
            "status": "active",
            "created_at": datetime(2026, 1, 3, tzinfo=timezone.utc),
        }

    def make_connection(self):
        return _FakeConn(self)


class _FakeCursor:
    def __init__(self, db: _StatefulDemoDB):
        self.db = db
        self._rows: list[tuple] = []
        self.rowcount: int = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params=None):
        q = str(query)
        p = params or ()
        self._rows = []
        self.rowcount = 0

        if "FROM app_auth.users" in q and "WHERE email = %s" in q:
            email = str(p[0]).lower()
            for u in self.db.users.values():
                if u["email"] == email:
                    if "password_hash" in q:
                        self._rows = [(u["id"], u["name"], u["email"], u["password_hash"], u["role"], u["is_active"], u["created_at"])]
                    else:
                        self._rows = [(u["id"], u["name"], u["email"], u["role"], u["is_active"], u["created_at"])]
                    break
            return

        if "INSERT INTO app_auth.users" in q:
            uid, name, email, pw_hash = str(p[0]), p[1], str(p[2]).lower(), p[3]
            role = "demo" if "'demo'" in q else "user"
            existing = next((u for u in self.db.users.values() if u["email"] == email), None)
            if existing:
                u = existing
            else:
                u = {
                    "id": uid,
                    "name": name,
                    "email": email,
                    "password_hash": pw_hash,
                    "role": role,
                    "is_active": True,
                    "created_at": datetime.now(timezone.utc),
                }
                self.db.users[uid] = u
            if "RETURNING id, name, email, role, is_active, created_at" in q:
                self._rows = [(u["id"], u["name"], u["email"], u["role"], u["is_active"], u["created_at"])]
            else:
                self._rows = [(u["id"], u["name"], u["email"], u["role"], u["created_at"])]
            return

        if "INSERT INTO app_auth.demo_dataset_access" in q and "SELECT %s, dataset_id, TRUE" in q:
            uid, ds_id = str(p[0]), str(p[1])
            if uid not in self.db.demo_access and ds_id in self.db.datasets:
                self.db.demo_access[uid] = {
                    "user_id": uid,
                    "dataset_id": ds_id,
                    "is_enabled": True,
                }
            return

        if "INSERT INTO app_auth.demo_dataset_access" in q and "VALUES (%s, %s, FALSE" in q:
            uid, ds_id = str(p[0]), str(p[1])
            self.db.demo_access[uid] = {"user_id": uid, "dataset_id": ds_id, "is_enabled": False}
            return

        if "INSERT INTO app_auth.demo_dataset_access" in q and "VALUES (%s, %s, TRUE" in q:
            uid, ds_id = str(p[0]), str(p[1])
            self.db.demo_access[uid] = {"user_id": uid, "dataset_id": ds_id, "is_enabled": True}
            return

        if "SELECT is_enabled" in q and "FROM app_auth.demo_dataset_access" in q:
            uid = str(p[0])
            entry = self.db.demo_access.get(uid)
            if entry is not None:
                self._rows = [(entry["is_enabled"],)]
            return

        if "DELETE FROM app_auth.user_sessions" in q:
            uid = str(p[0])
            now = datetime.now(timezone.utc)
            to_del = [
                sid for sid, s in self.db.sessions.items()
                if s["user_id"] == uid and s["expires_at"] < now
            ]
            for sid in to_del:
                del self.db.sessions[sid]
            self.rowcount = len(to_del)
            return

        if "SELECT COUNT(*)" in q and "FROM app_auth.user_sessions" in q:
            uid, win = str(p[0]), int(p[1])
            cutoff = datetime.now(timezone.utc) - timedelta(seconds=win)
            cnt = sum(
                1 for s in self.db.sessions.values()
                if s["user_id"] == uid and s.get("created_at", datetime.now(timezone.utc)) > cutoff
            )
            self._rows = [(cnt,)]
            return

        if "INSERT INTO app_auth.user_sessions" in q:
            sid, uid, rhash, csrf, expires_at = p
            self.db.sessions[str(sid)] = {
                "id": str(sid),
                "user_id": str(uid),
                "refresh_token_hash": rhash,
                "csrf_token": csrf,
                "expires_at": expires_at,
                "created_at": datetime.now(timezone.utc),
                "revoked_at": None,
            }
            return

        if "FROM app_auth.user_sessions s" in q and "WHERE s.refresh_token_hash = %s" in q:
            rhash = str(p[0])
            now = datetime.now(timezone.utc)
            for s in self.db.sessions.values():
                if s["refresh_token_hash"] == rhash and s["revoked_at"] is None and s["expires_at"] > now:
                    u = self.db.users.get(s["user_id"])
                    if u:
                        self._rows = [(s["id"], s["csrf_token"], u["id"], u["name"], u["email"], u["role"], u["is_active"], u["created_at"])]
                    break
            return

        if "UPDATE app_auth.user_sessions" in q and "SET refresh_token_hash = %s" in q:
            new_rhash, new_csrf, new_exp, sid = str(p[0]), str(p[1]), p[2], str(p[3])
            s = self.db.sessions.get(sid)
            if s and s["revoked_at"] is None:
                s["refresh_token_hash"] = new_rhash
                s["csrf_token"] = new_csrf
                s["expires_at"] = new_exp
            return

        if "FROM app_auth.user_sessions s" in q and "WHERE s.id = %s" in q:
            sid, uid = str(p[0]), str(p[1])
            s = self.db.sessions.get(sid)
            u = self.db.users.get(uid)
            now = datetime.now(timezone.utc)
            if s and u and s["user_id"] == uid and s["revoked_at"] is None and s["expires_at"] > now and u["is_active"]:
                self._rows = [(u["id"], u["name"], u["email"], u["role"], u["is_active"], u["created_at"], s["id"], s["csrf_token"])]
            return

        if "UPDATE app_auth.user_sessions" in q and "SET revoked_at = NOW()" in q:
            val = str(p[0])
            for s in self.db.sessions.values():
                if s["refresh_token_hash"] == val or s["id"] == val:
                    s["revoked_at"] = datetime.now(timezone.utc)
            return

        if "SELECT dataset_id" in q and "FROM app_auth.datasets" in q and "owner_user_id" not in q and "display_name" not in q:
            ds_id = str(p[0])
            if ds_id in self.db.datasets:
                self._rows = [(ds_id,)]
            elif "dataset_type = 'demo'" in q and datasets_store.DEMO_DATASET_ID in self.db.datasets:
                self._rows = [(datasets_store.DEMO_DATASET_ID,)]
            return

        if "SELECT dataset_id, owner_user_id, display_name, physical_table_name," in q and "physical_schema, dataset_type" in q:
            ds_id = str(p[0])
            d = self.db.datasets.get(ds_id)
            if d:
                self._rows = [(d["dataset_id"], d["owner_user_id"], d["display_name"], d["physical_table_name"], d["physical_schema"], d["dataset_type"])]
            return

        if "SELECT dataset_id, owner_user_id, display_name, physical_table_name," in q and "FROM app_auth.datasets" in q:
            if "WHERE (dataset_type = 'uploaded' AND owner_user_id = %s AND status = 'active')\n                       OR (dataset_type = 'demo' AND status = 'active' AND %s)" in q:
                uid, demo_enabled = str(p[0]), bool(p[1])
                for d in self.db.datasets.values():
                    if (
                        (d["dataset_type"] == "uploaded" and d["owner_user_id"] == uid and d["status"] == "active")
                        or (d["dataset_type"] == "demo" and d["status"] == "active" and demo_enabled)
                    ):
                        self._rows.append(self._dataset_tuple(d))
            elif "WHERE dataset_type = 'demo' AND status = 'active'" in q:
                self._rows = [
                    self._dataset_tuple(d)
                    for d in self.db.datasets.values()
                    if d["dataset_type"] == "demo" and d["status"] == "active"
                ]
            elif "WHERE dataset_id = %s OR (dataset_type = 'demo'" in q:
                ds_id = str(p[0])
                d = self.db.datasets.get(ds_id)
                if d:
                    self._rows = [self._dataset_tuple(d)]
            elif "WHERE dataset_id = %s" in q:
                ds_id = str(p[0])
                d = self.db.datasets.get(ds_id)
                if d:
                    self._rows = [self._dataset_tuple(d)]
            elif "WHERE physical_table_name = %s" in q:
                phys, uid = str(p[0]), str(p[1])
                for d in self.db.datasets.values():
                    if d["physical_table_name"] == phys and (d["owner_user_id"] == uid or d["dataset_type"] != "uploaded"):
                        self._rows = [self._dataset_tuple(d)]
                        break
            elif len(p) == 2:
                uid, role = str(p[0]), str(p[1])
                for d in self.db.datasets.values():
                    if (
                        (d["dataset_type"] == "uploaded" and d["owner_user_id"] == uid and d["status"] == "active")
                        or (d["dataset_type"] == "demo" and d["status"] == "active")
                        or (d["dataset_type"] == "legacy" and role == "admin")
                    ):
                        self._rows.append(self._dataset_tuple(d))
            return

        if "SELECT physical_table_name" in q and "FROM app_auth.datasets" in q:
            uid, role = str(p[0]), str(p[1])
            self._rows = [
                (d["physical_table_name"],)
                for d in self.db.datasets.values()
                if (d["dataset_type"] == "uploaded" and d["owner_user_id"] == uid and d["status"] == "active")
                or (d["dataset_type"] == "legacy" and role == "admin")
            ]
            return

        if "DROP TABLE IF EXISTS" in q:
            # Capture identifier string for assertion
            self.db.dropped_tables.append(("uploaded", q))
            return

        if "DELETE FROM app_auth.datasets" in q:
            ds_id, uid = str(p[0]), str(p[1])
            existing = self.db.datasets.get(ds_id)
            if existing and existing["owner_user_id"] == uid and existing["dataset_type"] == "uploaded":
                del self.db.datasets[ds_id]
                self.rowcount = 1
            return

    def _dataset_tuple(self, d: dict) -> tuple:
        return (
            d["dataset_id"],
            d["owner_user_id"],
            d["display_name"],
            d["physical_table_name"],
            d["physical_schema"],
            d["original_filename"],
            d["row_count"],
            d["column_count"],
            d["dataset_type"],
            d["status"],
            d["created_at"],
        )

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakeConn:
    def __init__(self, db: _StatefulDemoDB):
        self.db = db

    def cursor(self):
        return _FakeCursor(self.db)

    def commit(self):
        return None

    def rollback(self):
        return None

    def close(self):
        return None


class TestRecruiterDemoMode(unittest.TestCase):
    def setUp(self):
        self.db = _StatefulDemoDB()
        self.normal_uid = "11111111-1111-1111-1111-111111111111"
        self.other_uid = "22222222-2222-2222-2222-222222222222"
        self.normal_ds_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        self.other_ds_id = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"

        self.db.add_user(self.normal_uid, "Normal User", "alice@example.com", "AlicePass123", role="user")
        self.db.add_user(self.other_uid, "Other User", "bob@example.com", "BobPass123", role="user")
        self.db.add_uploaded_dataset(
            self.normal_ds_id,
            self.normal_uid,
            "Alice Sales",
            "uploaded_u_11111111_alice_sales",
        )
        self.db.add_uploaded_dataset(
            self.other_ds_id,
            self.other_uid,
            "Bob Private Data",
            "uploaded_u_22222222_bob_private_data",
        )

        with auth._DEMO_RATE_LOCK:
            auth._DEMO_LOGIN_ATTEMPTS.clear()

        self.fake_schema = {
            "orders": {"schema": "public", "row_count": 1000, "columns": [{"name": "order_id", "type": "integer"}]},
            "customers": {"schema": "public", "row_count": 200, "columns": [{"name": "customer_id", "type": "integer"}]},
            "uploaded_u_11111111_alice_sales": {"schema": "uploaded", "row_count": 25, "columns": [{"name": "sale", "type": "numeric"}]},
            "uploaded_u_22222222_bob_private_data": {"schema": "uploaded", "row_count": 25, "columns": [{"name": "secret", "type": "text"}]},
        }

    def _with_patches(self):
        return (
            patch("app.auth.get_auth_connection", side_effect=lambda: self.db.make_connection()),
            patch("app.datasets_store.get_auth_connection", side_effect=lambda: self.db.make_connection()),
            patch("app.datasets_store.inspect_database", return_value=self.fake_schema),
            patch("app.dashboard.inspect_database", return_value=self.fake_schema),
            patch("app.datasets_store.invalidate_schema_cache", return_value=None),
        )

    def test_one_click_demo_login_session_isolation_and_ai_pipeline(self):
        client = TestClient(app, base_url="https://testserver")
        anon_client = TestClient(app, base_url="https://testserver")
        p1, p2, p3, p4, p5 = self._with_patches()
        with p1, p2, p3, p4, p5:
            # 1. One-click demo auth succeeds with real session cookies and no password exposure
            resp = client.post("/auth/demo")
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertTrue(body["authenticated"])
            self.assertEqual(body["user"]["role"], "demo")
            self.assertTrue(body["user"]["is_demo"])
            self.assertNotIn("password", body["user"])
            self.assertIn(auth.ACCESS_COOKIE_NAME, resp.cookies)
            self.assertIn(auth.REFRESH_COOKIE_NAME, resp.cookies)
            self.assertIn(auth.CSRF_COOKIE_NAME, resp.cookies)
            csrf = body["user"]["csrf_token"]

            # 2. Password login into demo account is rejected
            bad_login = anon_client.post("/auth/login", json={"email": auth.DEMO_USER_EMAIL, "password": "anything"})
            self.assertEqual(bad_login.status_code, 401)

            # 3. Demo user sees ONLY Demo: Original E-Commerce Database
            ds_resp = client.get("/dashboard/datasets")
            self.assertEqual(ds_resp.status_code, 200)
            ds_payload = ds_resp.json()
            self.assertEqual([d["id"] for d in ds_payload["datasets"]], ["ecommerce"])
            self.assertEqual(ds_payload["demo_status"], {
                "is_demo_user": True,
                "demo_available": True,
                "can_restore_demo": False,
            })
            self.assertEqual(client.get("/uploaded-tables").json(), {"datasets": []})

            # 4. Demo user cannot access normal user's uploaded dataset
            forbidden_ov = client.get(f"/dashboard/dataset-overview?dataset={self.normal_ds_id}")
            self.assertEqual(forbidden_ov.status_code, 403)
            forbidden_q = client.post(
                "/query",
                json={"question": "Show Alice sales", "dataset": self.normal_ds_id},
                headers={"X-CSRF-Token": csrf},
            )
            self.assertEqual(forbidden_q.status_code, 403)

            # 5. Demo user can query the demo dataset via actual AI Analyst & dashboard summary
            with patch("app.dashboard.run_dashboard_query", return_value=[{
                "total_revenue": 145101258.31,
                "total_orders": 1000,
                "total_customers": 200,
                "total_refunds": 240,
                "total_refund_amount": 7879584.47,
                "average_order_value": 145101.26,
            }]):
                ov = client.get("/dashboard/dataset-overview?dataset=ecommerce")
                self.assertEqual(ov.status_code, 200)
                self.assertEqual(ov.json()["summary"]["total_orders"], 1000)

            with patch("app.main.classify_intent_detailed", return_value={"intent": "DATA", "confidence": 0.99, "method": "RULE_BASED", "reason": "ok"}), \
                 patch("app.main.run_query_pipeline", return_value={"sql": "SELECT COUNT(*) FROM orders", "columns": ["count"], "rows": [[1000]], "insights": "1,000 orders."}) as mock_pipe:
                q_resp = client.post(
                    "/query",
                    json={"question": "How many orders are there?", "dataset": "ecommerce"},
                    headers={"X-CSRF-Token": csrf},
                )
                self.assertEqual(q_resp.status_code, 200)
                self.assertEqual(q_resp.json()["result"]["rows"], [[1000]])
                _, kwargs = mock_pipe.call_args
                self.assertEqual(kwargs["dataset"], "ecommerce")
                self.assertEqual(kwargs["user_context"]["role"], "demo")

    def test_demo_user_csv_upload_list_query_delete_and_isolation(self):
        client = TestClient(app, base_url="https://testserver")
        p1, p2, p3, p4, p5 = self._with_patches()
        with p1, p2, p3, p4, p5:
            login_resp = client.post("/auth/demo")
            self.assertEqual(login_resp.status_code, 200)
            demo_uid = login_resp.json()["user"]["user_id"]
            csrf = login_resp.json()["user"]["csrf_token"]

            demo_ds_id = "cccccccc-cccc-cccc-cccc-cccccccccccc"
            demo_phys_table = datasets_store.build_user_physical_table_name(demo_uid, "uploaded_q4_metrics")
            self.fake_schema[demo_phys_table] = {
                "schema": "uploaded",
                "row_count": 3,
                "columns": [
                    {"name": "region", "type": "text"},
                    {"name": "revenue", "type": "numeric"},
                ],
            }

            def _fake_ingest(upload_file, custom_table_name=None, owner_user_id=None):
                # Ownership must match authenticated demo session ID, never user-supplied
                self.assertEqual(str(owner_user_id), demo_uid)
                self.db.add_uploaded_dataset(demo_ds_id, demo_uid, "Q4 Metrics", demo_phys_table)
                return {
                    "status": "success",
                    "dataset_id": demo_ds_id,
                    "display_name": "Q4 Metrics",
                    "schema": "uploaded",
                    "table_name": demo_phys_table,
                    "rows_imported": 3,
                    "columns": self.fake_schema[demo_phys_table]["columns"],
                }

            # 1. Demo user successfully uploads a CSV (CSRF required)
            self.assertEqual(
                client.post(
                    "/upload-csv",
                    files={"file": ("q4_metrics.csv", b"region,revenue\nNorth,100\n", "text/csv")},
                ).status_code,
                403,
            )
            with patch("app.main.ingest_csv_file", side_effect=_fake_ingest):
                up_resp = client.post(
                    "/upload-csv",
                    files={"file": ("q4_metrics.csv", b"region,revenue\nNorth,100\n", "text/csv")},
                    data={"table_name": "Q4 Metrics"},
                    headers={"X-CSRF-Token": csrf},
                )
            self.assertEqual(up_resp.status_code, 200)
            self.assertEqual(up_resp.json()["dataset_id"], demo_ds_id)

            # 2. Demo user sees BOTH their uploaded dataset and shared ecommerce (never Alice's/Bob's)
            listed = client.get("/dashboard/datasets").json()["datasets"]
            listed_ids = {d["id"] for d in listed}
            self.assertEqual(listed_ids, {demo_ds_id, "ecommerce"})
            self.assertNotIn(self.normal_ds_id, listed_ids)
            self.assertNotIn(self.other_ds_id, listed_ids)

            uploaded_only = client.get("/uploaded-tables").json()["datasets"]
            self.assertEqual([d["id"] for d in uploaded_only], [demo_ds_id])

            # 3. Demo user can query & view overview of their uploaded CSV
            with patch("app.dashboard._build_uploaded_overview", return_value={
                "dataset": demo_ds_id,
                "display_name": "Q4 Metrics",
                "type": "uploaded",
                "is_empty": False,
                "row_count": 3,
                "column_count": 2,
                "columns": self.fake_schema[demo_phys_table]["columns"],
                "kpis": [],
                "trend": {"title": "", "rows": []},
                "primary_chart": {"title": "", "rows": []},
                "primary_breakdown": {"title": "", "columns": [], "rows": []},
                "secondary_breakdown": {"title": "", "columns": [], "rows": []},
                "column_stats": [],
                "sample_records": {"title": "", "columns": [], "rows": []},
                "suggested_questions": [],
            }):
                ov_resp = client.get(f"/dashboard/dataset-overview?dataset={demo_ds_id}")
                self.assertEqual(ov_resp.status_code, 200)
                self.assertEqual(ov_resp.json()["display_name"], "Q4 Metrics")

            with patch("app.main.classify_intent_detailed", return_value={"intent": "DATA", "confidence": 0.99, "method": "RULE_BASED", "reason": "ok"}), \
                 patch("app.main.run_query_pipeline", return_value={"sql": "SELECT COUNT(*) FROM ...", "columns": ["count"], "rows": [[3]], "insights": "3 rows."}) as mock_pipe:
                q_resp = client.post(
                    "/query",
                    json={"question": "Total rows in Q4 Metrics", "dataset": demo_ds_id},
                    headers={"X-CSRF-Token": csrf},
                )
                self.assertEqual(q_resp.status_code, 200)
                _, kwargs = mock_pipe.call_args
                self.assertEqual(kwargs["dataset"], demo_phys_table)
                self.assertEqual(kwargs["user_context"]["user_id"], demo_uid)

            # 3b. When ecommerce is enabled and no dataset is specified, ecommerce remains default
            with patch("app.main.classify_intent_detailed", return_value={"intent": "DATA", "confidence": 0.99, "method": "RULE_BASED", "reason": "ok"}), \
                 patch("app.main.run_query_pipeline", return_value={"sql": "SELECT COUNT(*) FROM orders", "columns": ["count"], "rows": [[1000]], "insights": "1,000 orders."}) as mock_default:
                q_default = client.post(
                    "/query",
                    json={"question": "How many orders?"},
                    headers={"X-CSRF-Token": csrf},
                )
                self.assertEqual(q_default.status_code, 200)
                _, kwargs_default = mock_default.call_args
                self.assertEqual(kwargs_default["dataset"], "ecommerce")

            # 4. Shared demo delete keeps uploaded CSV listed and queryable independently
            self.assertEqual(client.post("/dashboard/demo-dataset/delete", headers={"X-CSRF-Token": csrf}).status_code, 200)
            after_demo_del = client.get("/dashboard/datasets").json()["datasets"]
            self.assertEqual([d["id"] for d in after_demo_del], [demo_ds_id])

            with patch("app.main.classify_intent_detailed", return_value={"intent": "DATA", "confidence": 0.99, "method": "RULE_BASED", "reason": "ok"}), \
                 patch("app.main.run_query_pipeline", return_value={"sql": "SELECT 3", "columns": ["c"], "rows": [[3]], "insights": "3"}) as mock_pipe2:
                q_implicit = client.post(
                    "/query",
                    json={"question": "Total rows"},
                    headers={"X-CSRF-Token": csrf},
                )
                self.assertEqual(q_implicit.status_code, 200)
                _, kwargs2 = mock_pipe2.call_args
                self.assertEqual(kwargs2["dataset"], demo_phys_table)

            # 4b. With 2+ uploaded CSVs and ecommerce disabled, omitting dataset requires explicit selection (400)
            demo_ds_id_2 = "dddddddd-dddd-dddd-dddd-dddddddddddd"
            demo_phys_table_2 = datasets_store.build_user_physical_table_name(demo_uid, "uploaded_q1_costs")
            self.db.add_uploaded_dataset(demo_ds_id_2, demo_uid, "Q1 Costs", demo_phys_table_2)
            with patch("app.main.classify_intent_detailed", return_value={"intent": "DATA", "confidence": 0.99, "method": "RULE_BASED", "reason": "ok"}):
                ambig_q = client.post(
                    "/query",
                    json={"question": "Total rows"},
                    headers={"X-CSRF-Token": csrf},
                )
                self.assertEqual(ambig_q.status_code, 400)
                with client.stream("POST", "/query/stream", json={"question": "Total rows"}, headers={"X-CSRF-Token": csrf}) as ambig_stream:
                    self.assertEqual(ambig_stream.status_code, 200)
                    self.assertIn("400", "".join(ambig_stream.iter_text()))
            self.assertEqual(client.delete(f"/dashboard/datasets/{demo_ds_id_2}", headers={"X-CSRF-Token": csrf}).status_code, 200)

            # 5. Demo user cannot delete shared ecommerce or another user's dataset
            self.assertEqual(
                client.delete(f"/dashboard/datasets/{datasets_store.DEMO_DATASET_ID}", headers={"X-CSRF-Token": csrf}).status_code,
                403,
            )
            self.assertEqual(
                client.delete("/dashboard/datasets/ecommerce", headers={"X-CSRF-Token": csrf}).status_code,
                403,
            )
            self.assertEqual(
                client.delete(f"/dashboard/datasets/{self.normal_ds_id}", headers={"X-CSRF-Token": csrf}).status_code,
                403,
            )
            self.assertEqual(
                client.get(f"/dashboard/dataset-overview?dataset={self.other_ds_id}").status_code,
                403,
            )

            # 6. Demo user CAN delete their own uploaded CSV
            del_own = client.delete(f"/dashboard/datasets/{demo_ds_id}", headers={"X-CSRF-Token": csrf})
            self.assertEqual(del_own.status_code, 200)
            self.assertNotIn(demo_ds_id, self.db.datasets)
            self.assertTrue(self.db.dropped_tables)
            self.assertEqual(client.get("/dashboard/datasets").json()["datasets"], [])

            # 7. Restoring shared ecommerce works cleanly afterward
            self.assertEqual(client.post("/dashboard/demo-dataset/restore", headers={"X-CSRF-Token": csrf}).status_code, 200)
            self.assertEqual([d["id"] for d in client.get("/dashboard/datasets").json()["datasets"]], ["ecommerce"])

    def test_delete_and_restore_demo_dataset_persistent_and_idempotent(self):
        client = TestClient(app, base_url="https://testserver")
        p1, p2, p3, p4, p5 = self._with_patches()
        with p1, p2, p3, p4, p5:
            login_resp = client.post("/auth/demo")
            csrf = login_resp.json()["user"]["csrf_token"]

            # CSRF required for delete/restore
            self.assertEqual(client.post("/dashboard/demo-dataset/delete").status_code, 403)

            # Delete Demo Dataset removes demo link only, preserving shared datasets entry
            del_resp = client.post("/dashboard/demo-dataset/delete", headers={"X-CSRF-Token": csrf})
            self.assertEqual(del_resp.status_code, 200)
            self.assertEqual(del_resp.json()["status"], "deleted")
            self.assertIn(datasets_store.DEMO_DATASET_ID, self.db.datasets)
            self.assertEqual(self.db.dropped_tables, [])

            # Persists across refresh and even subsequent demo login (no auto-restore)
            ds_after = client.get("/dashboard/datasets").json()
            self.assertEqual(ds_after["datasets"], [])
            self.assertTrue(ds_after["demo_status"]["can_restore_demo"])

            login_again = client.post("/auth/demo")
            csrf = login_again.json()["user"]["csrf_token"]
            self.assertEqual(client.get("/dashboard/datasets").json()["datasets"], [])

            # Backend blocks demo data access while deleted
            self.assertEqual(client.get("/dashboard/dataset-overview?dataset=ecommerce").status_code, 404)
            with patch("app.main.classify_intent_detailed", return_value={"intent": "DATA", "confidence": 0.99, "method": "RULE_BASED", "reason": "ok"}):
                blocked_q = client.post(
                    "/query",
                    json={"question": "What is total revenue?", "dataset": "ecommerce"},
                    headers={"X-CSRF-Token": csrf},
                )
                self.assertEqual(blocked_q.status_code, 404)

                blocked_implicit = client.post(
                    "/query",
                    json={"question": "What is total revenue?"},
                    headers={"X-CSRF-Token": csrf},
                )
                self.assertEqual(blocked_implicit.status_code, 404)

            # Policy RAG still works even when demo dataset is removed
            with patch("app.main.classify_intent_detailed", return_value={"intent": "DOCUMENT", "confidence": 0.99, "method": "RULE_BASED", "reason": "ok"}), \
                 patch("app.main.generate_answer", return_value="Return window is 30 days."):
                rag_resp = client.post(
                    "/query",
                    json={"question": "What is the return policy?"},
                    headers={"X-CSRF-Token": csrf},
                )
                self.assertEqual(rag_resp.status_code, 200)

            # Restore Demo Dataset twice -> idempotent, zero duplicates
            r1 = client.post("/dashboard/demo-dataset/restore", headers={"X-CSRF-Token": csrf})
            r2 = client.post("/dashboard/demo-dataset/restore", headers={"X-CSRF-Token": csrf})
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(len(self.db.demo_access), 1)
            self.assertEqual(len([d for d in self.db.datasets.values() if d["dataset_type"] == "demo"]), 1)
            self.assertEqual([d["id"] for d in client.get("/dashboard/datasets").json()["datasets"]], ["ecommerce"])

    def test_normal_user_login_logout_register_and_owned_dataset_delete_preserved(self):
        client = TestClient(app, base_url="https://testserver")
        p1, p2, p3, p4, p5 = self._with_patches()
        with p1, p2, p3, p4, p5:
            # Normal user login
            res = client.post("/auth/login", json={"email": "alice@example.com", "password": "AlicePass123"})
            self.assertEqual(res.status_code, 200)
            self.assertFalse(res.json()["user"]["is_demo"])
            csrf = res.json()["user"]["csrf_token"]

            # Normal user still sees ecommerce even if demo user deleted demo dataset
            demo_uid = "33333333-3333-3333-3333-333333333333"
            self.db.add_user(demo_uid, "Demo", auth.DEMO_USER_EMAIL, "unused", role="demo")
            self.db.demo_access[demo_uid] = {"user_id": demo_uid, "dataset_id": datasets_store.DEMO_DATASET_ID, "is_enabled": False}

            ds_ids = {d["id"] for d in client.get("/dashboard/datasets").json()["datasets"]}
            self.assertEqual(ds_ids, {self.normal_ds_id, "ecommerce"})

            # Normal user cannot call demo delete/restore
            self.assertEqual(client.post("/dashboard/demo-dataset/delete", headers={"X-CSRF-Token": csrf}).status_code, 403)

            # Normal user cannot delete shared ecommerce or another user's dataset
            self.assertEqual(client.delete(f"/dashboard/datasets/{datasets_store.DEMO_DATASET_ID}", headers={"X-CSRF-Token": csrf}).status_code, 403)
            self.assertEqual(client.delete(f"/dashboard/datasets/{self.other_ds_id}", headers={"X-CSRF-Token": csrf}).status_code, 403)

            # Normal user CAN delete their own uploaded dataset; repeated delete returns 404
            del_own = client.delete(f"/dashboard/datasets/{self.normal_ds_id}", headers={"X-CSRF-Token": csrf})
            self.assertEqual(del_own.status_code, 200)
            self.assertNotIn(self.normal_ds_id, self.db.datasets)
            self.assertTrue(self.db.dropped_tables)
            del_twice = client.delete(f"/dashboard/datasets/{self.normal_ds_id}", headers={"X-CSRF-Token": csrf})
            self.assertEqual(del_twice.status_code, 404)

            # Logout works
            out = client.post("/auth/logout", headers={"X-CSRF-Token": csrf})
            self.assertEqual(out.status_code, 200)
            self.assertEqual(client.get("/auth/me").status_code, 401)

            # Registration still works
            reg = client.post("/auth/register", json={
                "name": "Charlie Tester",
                "email": "charlie@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            })
            self.assertEqual(reg.status_code, 201)
            self.assertEqual(reg.json()["user"]["role"], "user")
            self.assertFalse(reg.json()["user"]["is_demo"])

    def test_demo_rate_limiting_and_kill_switch(self):
        client = TestClient(app, base_url="https://testserver")
        p1, p2, p3, p4, p5 = self._with_patches()
        with p1, p2, p3, p4, p5:
            with patch.dict(os.environ, {"DEMO_MODE_ENABLED": "false"}):
                self.assertEqual(client.post("/auth/demo").status_code, 403)

            # Active demo session is immediately blocked if DEMO_MODE_ENABLED flips false
            ok_login = client.post("/auth/demo")
            self.assertEqual(ok_login.status_code, 200)
            csrf = ok_login.json()["user"]["csrf_token"]
            with patch.dict(os.environ, {"DEMO_MODE_ENABLED": "false"}):
                self.assertEqual(client.get("/dashboard/datasets").status_code, 403)
                self.assertEqual(client.post("/auth/refresh", headers={"X-CSRF-Token": csrf}).status_code, 403)

            # Refresh works normally when enabled
            refreshed = client.post("/auth/refresh", headers={"X-CSRF-Token": csrf})
            self.assertEqual(refreshed.status_code, 200)
            self.assertTrue(refreshed.json()["user"]["is_demo"])

            with patch.object(auth, "DEMO_AUTH_RATE_LIMIT", 2):
                with auth._DEMO_RATE_LOCK:
                    auth._DEMO_LOGIN_ATTEMPTS.clear()
                self.assertEqual(client.post("/auth/demo").status_code, 200)
                self.assertEqual(client.post("/auth/demo").status_code, 200)
                limited = client.post("/auth/demo")
                self.assertEqual(limited.status_code, 429)

            # Bounded memory key cap prevents unbounded IP bucket growth
            with patch.object(auth, "MAX_DEMO_RATE_KEYS", 3), patch.object(auth, "DEMO_AUTH_RATE_LIMIT", 100):
                with auth._DEMO_RATE_LOCK:
                    auth._DEMO_LOGIN_ATTEMPTS.clear()
                for idx in range(5):
                    auth._enforce_demo_rate_limit(f"10.0.0.{idx}")
                self.assertLessEqual(len(auth._DEMO_LOGIN_ATTEMPTS), 3)

            # Cross-instance DB session cap limits bursts even across distinct client IPs
            with patch.object(auth, "DEMO_AUTH_RATE_LIMIT", 100), patch.object(auth, "DEMO_GLOBAL_RATE_LIMIT", 3):
                with auth._DEMO_RATE_LOCK:
                    auth._DEMO_LOGIN_ATTEMPTS.clear()
                res_global = client.post("/auth/demo", headers={"x-vercel-forwarded-for": "198.51.100.77"})
                self.assertEqual(res_global.status_code, 429)

    def test_fail_closed_security_edges_and_sse_streaming_block(self):
        client = TestClient(app, base_url="https://testserver")
        p1, p2, p3, p4, p5 = self._with_patches()
        with p1, p2, p3, p4, p5:
            login_resp = client.post("/auth/demo")
            self.assertEqual(login_resp.status_code, 200)
            csrf = login_resp.json()["user"]["csrf_token"]

            # Physical uploaded table name owned by another user fails closed (404 without leaking existence)
            self.assertEqual(
                client.get("/dashboard/dataset-overview?dataset=uploaded_u_11111111_alice_sales").status_code,
                404,
            )
            demo_uuid_no_hyphens = datasets_store.DEMO_DATASET_ID.replace("-", "")
            with patch("app.dashboard.run_dashboard_query", return_value=[]):
                self.assertEqual(
                    client.get(f"/dashboard/dataset-overview?dataset={demo_uuid_no_hyphens}").status_code,
                    200,
                )

            # Delete demo access, then verify HYBRID & SSE stream fail closed with 404
            self.assertEqual(client.post("/dashboard/demo-dataset/delete", headers={"X-CSRF-Token": csrf}).status_code, 200)
            with patch("app.main.classify_intent_detailed", return_value={"intent": "HYBRID", "confidence": 0.9, "method": "RULE_BASED", "reason": "ok"}):
                self.assertEqual(
                    client.post("/query", json={"question": "Compare orders with return policy"}, headers={"X-CSRF-Token": csrf}).status_code,
                    404,
                )
                with client.stream("POST", "/query/stream", json={"question": "Compare orders with return policy"}, headers={"X-CSRF-Token": csrf}) as s_resp:
                    self.assertEqual(s_resp.status_code, 200)
                    sse_text = "".join(s_resp.iter_text())
                    self.assertIn("event: error", sse_text)
                    self.assertIn("404", sse_text)

            # Missing demo_dataset_access row fails closed (access denied)
            self.db.demo_access.clear()
            self.assertEqual(client.get("/dashboard/dataset-overview?dataset=ecommerce").status_code, 404)

            # Global demo dataset archived fails closed even if demo_dataset_access is enabled
            self.assertEqual(client.post("/dashboard/demo-dataset/restore", headers={"X-CSRF-Token": csrf}).status_code, 200)
            self.db.datasets[datasets_store.DEMO_DATASET_ID]["status"] = "archived"
            self.assertEqual(client.get("/dashboard/dataset-overview?dataset=ecommerce").status_code, 404)

        # DB failure never accidentally grants access
        import psycopg2
        with patch("app.auth.get_auth_connection", side_effect=lambda: self.db.make_connection()), \
             patch("app.datasets_store.get_auth_connection", side_effect=psycopg2.OperationalError("db down")):
            demo_user = {"user_id": "33333333-3333-3333-3333-333333333333", "role": "demo"}
            with self.assertRaises(psycopg2.OperationalError):
                datasets_store.is_demo_dataset_enabled_for_user(demo_user)

    def test_migration_002_sql_is_additive_and_preserves_public_tables(self):
        mig = (PROJECT_ROOT / "database" / "migrations" / "002_demo_mode.sql").read_text(encoding="utf-8")
        rb = (PROJECT_ROOT / "database" / "migrations" / "002_rollback.sql").read_text(encoding="utf-8")
        self.assertIn("app_auth.demo_dataset_access", mig)
        self.assertIn("idx_demo_dataset_access_dataset", mig)
        self.assertIn("CHECK (role IN ('user', 'admin', 'demo'))", mig)
        self.assertIn("REVOKE ALL ON TABLE app_auth.demo_dataset_access FROM PUBLIC, ai_analyst_readonly", mig)
        self.assertNotIn("DROP TABLE IF EXISTS public", mig.upper())
        self.assertIn("DROP TABLE IF EXISTS app_auth.demo_dataset_access", rb)
        self.assertIn("WHERE role = 'demo'", rb)
        self.assertIn("DELETE FROM app_auth.user_sessions", rb)


if __name__ == "__main__":
    unittest.main()
