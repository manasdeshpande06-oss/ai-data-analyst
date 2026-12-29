"""Phase 3 tests for centralized Gemini client, error mapping, and all 6 migrated modules."""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from google.genai import errors as genai_errors

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import llm_client  # noqa: E402
from app.auth import get_current_user, verify_csrf  # noqa: E402
from app.hybrid_answer import generate_hybrid_answer, generate_hybrid_answer_stream  # noqa: E402
from app.hybrid_decomposer import decompose_hybrid_question  # noqa: E402
from app.insight_generator import generate_insights  # noqa: E402
from app.intent_router import classify_intent_detailed, classify_with_llm  # noqa: E402
from app.main import app  # noqa: E402
from app.rag_answer import generate_answer, generate_answer_stream  # noqa: E402
from app.sql_generator import correct_sql, generate_sql  # noqa: E402


class TestLLMClientAndErrorHandling(unittest.TestCase):
    def setUp(self):
        llm_client._CACHED_CLIENTS.clear()

    def tearDown(self):
        llm_client._CACHED_CLIENTS.clear()

    def test_default_model_and_missing_key(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GEMINI_MODEL": ""}, clear=False):
            with patch("app.llm_client.load_dotenv"):
                self.assertEqual(llm_client.get_gemini_model(), "gemini-3.5-flash-lite")
                with self.assertRaises(llm_client.LLMConfigurationError) as ctx:
                    llm_client.generate_text("hello")
                self.assertEqual(ctx.exception.status_code, 503)

    def test_env_model_override(self):
        with patch.dict(os.environ, {"GEMINI_MODEL": "gemini-2.5-flash-lite"}, clear=False):
            with patch("app.llm_client.load_dotenv"):
                self.assertEqual(llm_client.get_gemini_model(), "gemini-2.5-flash-lite")

    def test_explicit_error_mapping_and_secret_safety(self):
        secret = "AIzaSecretTestKey987654321"
        cases = [
            (
                genai_errors.APIError(
                    400,
                    {"error": {"message": f"API key not valid: {secret}", "status": "INVALID_ARGUMENT"}},
                ),
                llm_client.LLMAuthError,
                502,
            ),
            (
                genai_errors.APIError(
                    403,
                    {"error": {"message": "Permission denied", "status": "PERMISSION_DENIED"}},
                ),
                llm_client.LLMAuthError,
                502,
            ),
            (
                genai_errors.APIError(
                    429,
                    {"error": {"message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}},
                ),
                llm_client.LLMRateLimitError,
                429,
            ),
            (
                TimeoutError("timed out"),
                llm_client.LLMTimeoutError,
                504,
            ),
            (
                ConnectionError("DNS resolution failed"),
                llm_client.LLMNetworkError,
                503,
            ),
        ]

        mock_client = MagicMock()
        for exc, expected_cls, expected_code in cases:
            mock_client.models.generate_content.side_effect = exc
            with patch("app.llm_client._get_client", return_value=mock_client):
                with self.assertRaises(expected_cls) as ctx:
                    llm_client.generate_text("test prompt")
                self.assertEqual(ctx.exception.status_code, expected_code)
                self.assertNotIn(secret, ctx.exception.detail)

    def test_empty_and_malformed_responses_raise_response_error(self):
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = SimpleNamespace(
            text="   ", candidates=[], prompt_feedback=None
        )
        with patch("app.llm_client._get_client", return_value=mock_client):
            with self.assertRaises(llm_client.LLMResponseError):
                llm_client.generate_text("prompt")

        mock_client.models.generate_content.return_value = SimpleNamespace(
            text="{not valid json", candidates=[], prompt_feedback=None
        )
        with patch("app.llm_client._get_client", return_value=mock_client):
            with self.assertRaises(llm_client.LLMResponseError):
                llm_client.generate_json("prompt")

        mock_client.models.generate_content_stream.return_value = iter([])
        with patch("app.llm_client._get_client", return_value=mock_client):
            with self.assertRaises(llm_client.LLMResponseError):
                list(llm_client.stream_text("prompt"))


class TestMigratedModules(unittest.TestCase):
    def test_intent_router_success_and_error_propagation(self):
        with patch(
            "app.intent_router.generate_json",
            return_value={
                "intent": "DOCUMENT",
                "confidence": 0.94,
                "reason": "Asks about company procedure.",
            },
        ) as mock_gen:
            res = classify_with_llm("How can sellers appeal suspension?")
            mock_gen.assert_called_once()
            self.assertEqual(res["intent"], "DOCUMENT")
            self.assertEqual(res["method"], "LLM")

        with patch(
            "app.intent_router.generate_json",
            side_effect=llm_client.LLMRateLimitError(),
        ):
            with self.assertRaises(llm_client.LLMRateLimitError):
                classify_intent_detailed("Unmatched question for LLM")

    def test_hybrid_decomposer(self):
        with patch(
            "app.hybrid_decomposer.generate_json",
            return_value={
                "data_question": "How many refunds were issued?",
                "document_question": "How are refunds processed?",
            },
        ):
            res = decompose_hybrid_question(
                "How many refunds were issued, and how are refunds processed?"
            )
            self.assertEqual(res["data_question"], "How many refunds were issued?")
            self.assertEqual(res["document_question"], "How are refunds processed?")

        with patch("app.hybrid_decomposer.generate_json", return_value={"data_question": "Q"}):
            err = decompose_hybrid_question("Bad output")
            self.assertIn("error", err)

    def test_sql_generator_and_corrector(self):
        schema = {
            "orders": {
                "schema": "public",
                "columns": [
                    {"name": "order_id", "type": "integer"},
                    {"name": "status", "type": "character varying"},
                ],
                "primary_keys": ["order_id"],
                "foreign_keys": [],
            }
        }
        with patch(
            "app.sql_generator.generate_text",
            return_value="```sql\nSELECT COUNT(*) AS total_orders FROM orders;\n```",
        ) as mock_gen:
            sql = generate_sql("How many orders are there?", dataset="ecommerce", retrieved_schema=schema)
            mock_gen.assert_called_once()
            self.assertEqual(sql, "SELECT COUNT(*) AS total_orders FROM orders;")

        with patch(
            "app.sql_generator.generate_text",
            return_value="SELECT status, COUNT(*) FROM orders GROUP BY status;",
        ):
            fixed = correct_sql(
                "Orders by status",
                "SELECT bad FROM orders;",
                "column bad does not exist",
                dataset="ecommerce",
                retrieved_schema=schema,
            )
            self.assertEqual(fixed, "SELECT status, COUNT(*) FROM orders GROUP BY status;")

    def test_rag_answer_and_streaming(self):
        fake_chunks = [
            {"filename": "return_policy.txt", "chunk_id": 0, "score": 0.85, "text": "Returns within 30 days."}
        ]
        with patch("app.rag_answer.search_documents", return_value=fake_chunks):
            with patch("app.rag_answer.generate_text", return_value="Items can be returned within 30 days."):
                ans = generate_answer("What is the return policy?")
                self.assertIn("Items can be returned within 30 days.", ans)
                self.assertIn("Sources:\n- return_policy.txt", ans)

            with patch("app.rag_answer.stream_text", return_value=iter(["Items can be returned ", "within 30 days."])):
                streamed = "".join(generate_answer_stream("What is the return policy?"))
                self.assertIn("Items can be returned within 30 days.", streamed)
                self.assertIn("Sources:\n- return_policy.txt", streamed)

    def test_hybrid_answer_and_streaming(self):
        data_res = {"columns": ["refund_count"], "rows": [(42,)]}
        with patch("app.hybrid_answer.generate_text", return_value="42 refunds were issued under the policy."):
            ans = generate_hybrid_answer("Refund count and policy?", data_res, "30-day window.")
            self.assertEqual(ans, "42 refunds were issued under the policy.")

        with patch("app.hybrid_answer.stream_text", return_value=iter(["42 refunds ", "under 30-day policy."])):
            streamed = "".join(
                generate_hybrid_answer_stream("Refund count and policy?", data_res, "30-day window.")
            )
            self.assertEqual(streamed, "42 refunds under 30-day policy.")

    def test_insight_generator_fallback_and_error_propagation(self):
        custom_facts = {"note": "custom summary only", "categories": ["Electronics"]}
        with patch(
            "app.insight_generator.generate_text",
            return_value="Key Finding:\nElectronics appears in returned results.",
        ) as mock_gen:
            with patch(
                "app.insight_generator.validate_insights",
                return_value="Key Finding:\nElectronics appears in returned results.",
            ):
                out = generate_insights("Summarize electronics", custom_facts)
                mock_gen.assert_called_once()
                self.assertIn("Electronics", out)

        with patch(
            "app.insight_generator.generate_text",
            side_effect=llm_client.LLMAuthError(),
        ):
            with self.assertRaises(llm_client.LLMAuthError):
                generate_insights("Summarize electronics", custom_facts)

    def test_fastapi_query_and_stream_contracts_with_gemini_mocks(self):
        client = TestClient(app)
        user = {
            "user_id": "11111111-1111-1111-1111-111111111111",
            "name": "Tester",
            "email": "tester@example.com",
            "role": "user",
            "csrf_token": "csrf-ok",
        }
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[verify_csrf] = lambda: user
        try:
            with patch("app.main.get_authorized_uploaded_tables", return_value=set()):
                with patch("app.main.generate_answer", return_value="Return window is 30 days.\n\nSources:\n- return_policy.txt"):
                    resp = client.post("/query", json={"question": "What is the return policy?"})
                    self.assertEqual(resp.status_code, 200)
                    body = resp.json()
                    self.assertEqual(body["intent"], "DOCUMENT")
                    self.assertEqual(body["document_scope"], "shared_policy")
                    self.assertIn("Return window is 30 days.", body["answer"])

                with patch("app.main.generate_answer_stream", return_value=iter(["Chunk A ", "Chunk B"])):
                    with client.stream("POST", "/query/stream", json={"question": "What is the return policy?"}) as s_resp:
                        self.assertEqual(s_resp.status_code, 200)
                        sse_body = "".join(s_resp.iter_text())
                        self.assertIn("event: token", sse_body)
                        self.assertIn("Chunk A ", sse_body)
                        self.assertIn("event: done", sse_body)

                with patch("app.main.generate_answer", side_effect=llm_client.LLMRateLimitError()):
                    rate_resp = client.post("/query", json={"question": "What is the return policy?"})
                    self.assertEqual(rate_resp.status_code, 429)

                with patch("app.main.generate_answer_stream", side_effect=llm_client.LLMAuthError()):
                    with client.stream("POST", "/query/stream", json={"question": "What is the return policy?"}) as err_stream:
                        self.assertEqual(err_stream.status_code, 200)
                        sse_err = "".join(err_stream.iter_text())
                        self.assertIn("event: error", sse_err)
                        self.assertIn("GEMINI_API_KEY", sse_err)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()

