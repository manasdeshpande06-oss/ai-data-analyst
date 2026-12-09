"""Focused production reliability tests for LLM retries, DB pooling, SSE, and Overview isolation."""

import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import psycopg2
from fastapi.testclient import TestClient
from google.genai import errors as genai_errors

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import auth, chart_generator, dashboard, llm_client, result_analyzer, sql_executor, vector_store  # noqa: E402
from app.auth import get_current_user, verify_csrf  # noqa: E402
from app.main import app  # noqa: E402


class TestLLMRetryAndStreamSafety(unittest.TestCase):
    def setUp(self):
        llm_client._CACHED_CLIENTS.clear()

    def tearDown(self):
        llm_client._CACHED_CLIENTS.clear()

    def test_generate_text_retries_transient_429_then_succeeds(self):
        rate_err = genai_errors.APIError(
            429,
            {"error": {"message": "Quota temporarily exhausted", "status": "RESOURCE_EXHAUSTED"}},
        )
        ok_resp = SimpleNamespace(text="DATRIX_RECOVERED", candidates=[], prompt_feedback=None)
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [rate_err, ok_resp]

        with patch("app.llm_client._get_client", return_value=mock_client), \
             patch("app.llm_client._retry_sleep") as mock_sleep:
            out = llm_client.generate_text("hello")

        self.assertEqual(out, "DATRIX_RECOVERED")
        self.assertEqual(mock_client.models.generate_content.call_count, 2)
        mock_sleep.assert_called_once()

    def test_generate_text_does_not_retry_auth_error(self):
        auth_err = genai_errors.APIError(
            403,
            {"error": {"message": "Permission denied", "status": "PERMISSION_DENIED"}},
        )
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = auth_err

        with patch("app.llm_client._get_client", return_value=mock_client), \
             patch("app.llm_client._retry_sleep") as mock_sleep:
            with self.assertRaises(llm_client.LLMAuthError):
                llm_client.generate_text("hello")

        self.assertEqual(mock_client.models.generate_content.call_count, 1)
        mock_sleep.assert_not_called()

    def test_stream_text_retries_before_first_token_only(self):
        net_err = ConnectionError("temporary reset")
        good_stream = iter([
            SimpleNamespace(text="Hello ", candidates=[], prompt_feedback=None),
            SimpleNamespace(text="world", candidates=[], prompt_feedback=None),
        ])
        mock_client = MagicMock()
        mock_client.models.generate_content_stream.side_effect = [net_err, good_stream]

        with patch("app.llm_client._get_client", return_value=mock_client), \
             patch("app.llm_client._retry_sleep") as mock_sleep:
            tokens = list(llm_client.stream_text("hi"))

        self.assertEqual("".join(tokens), "Hello world")
        self.assertEqual(mock_client.models.generate_content_stream.call_count, 2)
        mock_sleep.assert_called_once()

    def test_stream_text_does_not_retry_mid_stream_after_token_emitted(self):
        def broken_midstream():
            yield SimpleNamespace(text="Partial ", candidates=[], prompt_feedback=None)
            raise ConnectionError("mid-stream disconnect")

        mock_client = MagicMock()
        mock_client.models.generate_content_stream.return_value = broken_midstream()

        with patch("app.llm_client._get_client", return_value=mock_client), \
             patch("app.llm_client._retry_sleep") as mock_sleep:
            gen = llm_client.stream_text("hi")
            self.assertEqual(next(gen), "Partial ")
            with self.assertRaises(llm_client.LLMNetworkError):
                next(gen)

        self.assertEqual(mock_client.models.generate_content_stream.call_count, 1)
        mock_sleep.assert_not_called()


class TestHealthAndAIRoutesHardening(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.test_user = {
            "user_id": "11111111-1111-1111-1111-111111111111",
            "name": "Tester",
            "email": "tester@example.com",
            "role": "user",
            "csrf_token": "csrf-ok",
        }

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_health_endpoint_reports_db_status_independently(self):
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = (1,)
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("app.main.get_connection", return_value=mock_conn), \
             patch("app.main.get_gemini_api_key", return_value="dummy-key"):
            ok_resp = self.client.get("/health")
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.json()["status"], "healthy")
        self.assertEqual(ok_resp.json()["database"], "connected")
        self.assertTrue(ok_resp.json()["llm_configured"])
        self.assertIn("x-request-id", ok_resp.headers)

        with patch("app.main.get_connection", side_effect=psycopg2.OperationalError("down")), \
             patch("app.main.get_gemini_api_key", side_effect=llm_client.LLMConfigurationError()):
            bad_resp = self.client.get("/health")
        self.assertEqual(bad_resp.status_code, 503)
        self.assertEqual(bad_resp.json()["status"], "degraded")
        self.assertEqual(bad_resp.json()["database"], "unavailable")
        self.assertFalse(bad_resp.json()["llm_configured"])

    def test_all_four_intent_routes_and_stream_error_handling(self):
        app.dependency_overrides[get_current_user] = lambda: self.test_user
        app.dependency_overrides[verify_csrf] = lambda: self.test_user

        with patch("app.main._resolve_query_scope", return_value=(None, "ecommerce", set())):
            # 1. DATA route (empty rows handled cleanly)
            with patch(
                "app.main.classify_intent_detailed",
                return_value={"intent": "DATA", "confidence": 0.9, "method": "RULE_BASED"},
            ), patch(
                "app.main.run_query_pipeline",
                return_value={
                    "question": "Any orders?",
                    "sql": "SELECT COUNT(*) FROM orders;",
                    "columns": ["count"],
                    "rows": [],
                    "analysis": {"result_type": "empty", "chart_type": None},
                    "result_facts": {"message": "No data available for analysis."},
                    "chart_available": False,
                    "chart": None,
                    "insights": "Insufficient numerical data to generate business insights.",
                },
            ):
                r_data = self.client.post("/query", json={"question": "Any orders?"})
                self.assertEqual(r_data.status_code, 200)
                self.assertEqual(r_data.json()["intent"], "DATA")

            # 2. DOCUMENT route
            with patch(
                "app.main.classify_intent_detailed",
                return_value={"intent": "DOCUMENT", "confidence": 0.9, "method": "RULE_BASED"},
            ), patch("app.main.generate_answer", return_value="Return within 30 days."):
                r_doc = self.client.post("/query", json={"question": "Return policy?"})
                self.assertEqual(r_doc.status_code, 200)
                self.assertEqual(r_doc.json()["intent"], "DOCUMENT")

            # 3. HYBRID route (surface clarification cleanly)
            with patch(
                "app.main.classify_intent_detailed",
                return_value={"intent": "HYBRID", "confidence": 0.9, "method": "RULE_BASED"},
            ), patch(
                "app.main.run_hybrid_question",
                return_value={"clarification_needed": True, "message": "Specify dataset", "candidate_tables": ["t1", "t2"]},
            ):
                r_hyb = self.client.post("/query", json={"question": "Sales and policy?"})
                self.assertEqual(r_hyb.status_code, 200)
                self.assertEqual(r_hyb.json()["intent"], "AMBIGUOUS")

            # 4. AMBIGUOUS route
            with patch(
                "app.main.classify_intent_detailed",
                return_value={"intent": "AMBIGUOUS", "confidence": 0.95, "method": "RULE_BASED"},
            ):
                r_amb = self.client.post("/query", json={"question": "Hello there"})
                self.assertEqual(r_amb.status_code, 200)
                self.assertEqual(r_amb.json()["intent"], "AMBIGUOUS")

            # 5. VectorStoreError mapped cleanly to 503 (never generic 500)
            with patch(
                "app.main.classify_intent_detailed",
                return_value={"intent": "DOCUMENT", "confidence": 0.9, "method": "RULE_BASED"},
            ), patch(
                "app.main.generate_answer",
                side_effect=vector_store.VectorStoreError("Embedding cache missing."),
            ):
                r_vec = self.client.post("/query", json={"question": "Shipping policy?"})
                self.assertEqual(r_vec.status_code, 503)
                self.assertIn("Embedding cache missing", r_vec.json()["detail"])

        # 6. Pre-stream DB outage returns 503 JSON, and mid-stream DB outage emits SSE error event
        with patch(
            "app.main._resolve_query_scope",
            side_effect=psycopg2.OperationalError("Neon waking up"),
        ):
            pre_err = self.client.post("/query/stream", json={"question": "Total sales?"})
            self.assertEqual(pre_err.status_code, 503)
            self.assertIn("temporarily unavailable", pre_err.json()["detail"].lower())

        with patch("app.main._resolve_query_scope", return_value=(None, "ecommerce", set())), \
             patch("app.main.classify_intent_detailed", return_value={"intent": "DATA", "confidence": 0.9, "method": "RULE_BASED"}), \
             patch("app.main.prepare_data_payload", side_effect=psycopg2.OperationalError("Mid-stream drop")):
            with self.client.stream("POST", "/query/stream", json={"question": "Total sales?"}) as s_err:
                self.assertEqual(s_err.status_code, 200)
                body = "".join(s_err.iter_text())
                self.assertIn("event: error", body)
                self.assertIn("temporarily unavailable", body.lower())


class TestDatabaseAndOverviewResilience(unittest.TestCase):
    def tearDown(self):
        app.dependency_overrides.clear()

    def test_auth_db_unavailable_returns_503_not_401(self):
        client = TestClient(app)
        token = auth.create_access_token("u-1", "s-1", "user")
        client.cookies.set(auth.ACCESS_COOKIE_NAME, token)
        with patch("app.auth.get_auth_connection", side_effect=psycopg2.OperationalError("down")):
            resp = client.get("/auth/me")
        self.assertEqual(resp.status_code, 503)

    def test_execute_sql_maps_timeout_and_operational_errors_cleanly(self):
        mock_cur = MagicMock()
        mock_cur.execute.side_effect = [None, None, None, psycopg2.errors.QueryCanceled("timeout")]
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("app.sql_executor.get_connection", return_value=mock_conn):
            res_timeout = sql_executor.execute_sql("SELECT * FROM orders;")
        self.assertIn("timed out", res_timeout["error"].lower())

        with patch("app.sql_executor.get_connection", side_effect=psycopg2.OperationalError("lost")):
            res_conn = sql_executor.execute_sql("SELECT * FROM orders;")
        self.assertIn("temporarily unavailable", res_conn["error"].lower())

    def test_result_analyzer_ignores_boolean_as_numeric(self):
        analysis = result_analyzer.analyze_result(
            ["department", "is_active"],
            [("Sales", True), ("Engineering", False)],
            "Show active status by department",
        )
        self.assertEqual(analysis["result_type"], "table")
        self.assertIsNone(analysis["chart_type"])

    def test_uploaded_overview_batches_queries_and_isolates_section_errors(self):
        info = {
            "schema": "uploaded",
            "row_count": 3,
            "columns": [
                {"name": "region", "type": "text"},
                {"name": "sales", "type": "numeric"},
                {"name": "order_date", "type": "date"},
            ],
        }
        record = {"dataset_id": "ds-123", "display_name": "Sales CSV"}

        call_count = {"n": 0}

        def fake_readonly(query, user_context=None):
            call_count["n"] += 1
            n = call_count["n"]
            if n == 1:
                # Single batched count + distinct query for _analyze_uploaded_columns
                return ["count", "d_region"], [[3, 2]]
            if n == 2:
                # KPIs
                return ["avg", "sum", "min", "max"], [[100.0, 300.0, 50.0, 150.0]]
            if n == 3:
                # Trend fails transiently -> section must isolate!
                from fastapi import HTTPException
                raise HTTPException(status_code=504, detail="Dashboard query timed out.")
            if n == 4:
                # Primary chart still succeeds!
                return ["label", "avg_value", "record_count"], [["West", 150.0, 2], ["East", 75.0, 1]]
            if n == 5:
                # Primary breakdown
                return ["region", "avg_sales", "record_count", "total_sales"], [["West", 150.0, 2, 300.0]]
            if n == 6:
                # Batched column_stats for all 3 columns in ONE query
                return [], [[3, 2, 3, 3, 50.0, 100.0, 150.0, 3, 3]]
            # Sample records
            return ["region", "sales", "order_date"], [["West", 150.0, "2024-01-01"]]

        with patch("app.dashboard._run_readonly_sql", side_effect=fake_readonly):
            overview = dashboard._build_uploaded_overview("uploaded_u_1_sales", info, dataset_record=record)

        self.assertEqual(call_count["n"], 7)
        self.assertIn("trend", overview["section_errors"])
        self.assertEqual(overview["trend"]["rows"], [])
        self.assertEqual(len(overview["kpis"]), 6)
        self.assertEqual(len(overview["primary_chart"]["rows"]), 2)
        self.assertEqual(len(overview["column_stats"]), 3)

    def test_ecommerce_dataset_overview_isolates_failed_subsection(self):
        user = {"user_id": "u-1", "role": "user", "csrf_token": "c"}
        app.dependency_overrides[get_current_user] = lambda: user
        client = TestClient(app)

        from fastapi import HTTPException
        with patch("app.dashboard._validate_dataset_selection", return_value=("ecommerce", None, {}, {"dataset_type": "demo"})), \
             patch("app.dashboard.dashboard_summary", return_value={"total_revenue": 5000}), \
             patch("app.dashboard.revenue_trend", return_value=[{"month": "Jan 2024", "revenue": 5000}]), \
             patch("app.dashboard.top_products", side_effect=HTTPException(status_code=503, detail="Database service is temporarily unavailable.")), \
             patch("app.dashboard.order_analytics", return_value=[{"status": "delivered", "order_count": 10}]), \
             patch("app.dashboard.refund_analytics", return_value=[]):
            resp = client.get("/dashboard/dataset-overview?dataset=ecommerce")

        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertEqual(payload["summary"]["total_revenue"], 5000)
        self.assertEqual(len(payload["revenue_trend"]), 1)
        self.assertEqual(payload["top_products"], [])
        self.assertIn("top_products", payload["section_errors"])


class TestChartAndHuggingFaceHardening(unittest.TestCase):
    def test_pandas_pinned_and_locked_for_vercel_and_charts_render(self):
        py_cfg = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        deps = [dep.split(";")[0].strip() for dep in py_cfg["project"]["dependencies"]]
        self.assertIn("pandas==3.1.2", deps)

        lock_cfg = tomllib.loads((PROJECT_ROOT / "uv.lock").read_text(encoding="utf-8"))
        pandas_pkgs = [p for p in lock_cfg["package"] if p["name"] == "pandas"]
        self.assertEqual(len(pandas_pkgs), 1)
        self.assertEqual(pandas_pkgs[0]["version"], "3.1.2")
        self.assertTrue(
            any("manylinux" in w.get("url", "") and "x86_64" in w.get("url", "") for w in pandas_pkgs[0].get("wheels", []))
        )

        bar_fig = chart_generator.generate_chart({
            "chart_type": "bar",
            "columns": ["product_name", "revenue"],
            "rows": [("Alpha", 120.5), ("Beta", 85.0)],
            "x_column": "product_name",
            "y_column": "revenue",
        })
        self.assertIsNotNone(bar_fig)
        self.assertEqual(len(bar_fig.data), 1)

        line_fig = chart_generator.generate_chart({
            "chart_type": "line",
            "columns": ["month", "revenue"],
            "rows": [("2025-01", 100.0), ("2025-02", 150.0)],
            "x_column": "month",
            "y_column": "revenue",
        })
        self.assertIsNotNone(line_fig)

        pie_fig = chart_generator.generate_chart({
            "chart_type": "pie",
            "columns": ["category", "revenue"],
            "rows": [("Electronics", 200.0), ("Books", 50.0)],
            "names_column": "category",
            "values_column": "revenue",
        })
        self.assertIsNotNone(pie_fig)

    def test_optional_hf_token_support_and_secret_redaction(self):
        orig_model = vector_store._EMBEDDING_MODEL
        orig_cls = vector_store.SentenceTransformer
        vector_store._EMBEDDING_MODEL = None
        secret_tok = "hf_test_secret_token_987654321"
        try:
            # 1. With HF_TOKEN set, online fallback passes token=hf_token
            fake_instance = MagicMock()
            fake_cls = MagicMock(side_effect=[OSError("cold miss"), fake_instance])
            with tempfile.TemporaryDirectory() as tmpdir:
                with patch.dict(
                    os.environ,
                    {"HF_HOME": tmpdir, "HF_HUB_OFFLINE": "", "TRANSFORMERS_OFFLINE": "", "HF_TOKEN": secret_tok},
                ):
                    with patch.object(vector_store, "SentenceTransformer", fake_cls):
                        loaded = vector_store._load_embedding_model()
            self.assertIs(loaded, fake_instance)
            fake_cls.assert_any_call(vector_store.MODEL_NAME, local_files_only=True)
            fake_cls.assert_any_call(vector_store.MODEL_NAME, token=secret_tok)

            # 2. If remote load fails while HF_TOKEN is set, token is redacted in raised VectorStoreError
            vector_store._EMBEDDING_MODEL = None
            err_cls = MagicMock(side_effect=[OSError("cold miss"), RuntimeError(f"auth failed with {secret_tok}")])
            with tempfile.TemporaryDirectory() as tmpdir:
                with patch.dict(
                    os.environ,
                    {"HF_HOME": tmpdir, "HF_HUB_OFFLINE": "", "TRANSFORMERS_OFFLINE": "", "HF_TOKEN": secret_tok},
                ):
                    with patch.object(vector_store, "SentenceTransformer", err_cls):
                        with self.assertRaises(vector_store.VectorStoreError) as ctx:
                            vector_store._load_embedding_model()
            self.assertNotIn(secret_tok, str(ctx.exception))
            self.assertIn("[REDACTED]", str(ctx.exception))

            # 3. Placeholder or unset HF_TOKEN returns None and preserves token-less call
            vector_store._EMBEDDING_MODEL = None
            with patch.dict(os.environ, {"HF_TOKEN": "your_hf_token_here"}):
                self.assertIsNone(vector_store.resolve_hf_token())
        finally:
            vector_store._EMBEDDING_MODEL = orig_model
            vector_store.SentenceTransformer = orig_cls

    def test_frontend_and_backend_vercel_configs_isolated(self):
        import json

        root_cfg = json.loads((PROJECT_ROOT / "vercel.json").read_text(encoding="utf-8"))
        frontend_cfg = json.loads((PROJECT_ROOT / "frontend" / "vercel.json").read_text(encoding="utf-8"))

        self.assertEqual(root_cfg.get("framework"), "fastapi")
        self.assertIn("app/main.py", root_cfg.get("functions", {}))
        self.assertEqual(frontend_cfg.get("framework"), "nextjs")
        self.assertNotIn("functions", frontend_cfg)


if __name__ == "__main__":
    unittest.main()

