"""Offline unit tests for the Datrix SQL and RAG evaluation framework."""

from datetime import date, datetime
from decimal import Decimal
import json
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.evaluation.benchmark import SQL_BENCHMARK
from app.evaluation.evaluate import ECOMMERCE_TABLES
from app.evaluation.rag_evaluator import (
    RAG_BENCHMARK_PATH,
    compute_retrieval_metrics,
    evaluate_deterministic_answer_criteria,
    load_rag_benchmark,
    summarize_rag_results,
)
from app.evaluation.sql_evaluator import (
    classify_pipeline_error,
    compare_results,
    evaluate_single_case,
    summarize_sql_results,
)
from app.sql_validator import validate_sql


class TestSQLBenchmarkAndEvaluator(unittest.TestCase):
    def test_sql_benchmark_has_40_unique_valid_cases_and_required_coverage(self):
        self.assertEqual(len(SQL_BENCHMARK), 40)
        ids = [item["id"] for item in SQL_BENCHMARK]
        self.assertEqual(ids, list(range(1, 41)))

        difficulties = {item["difficulty"] for item in SQL_BENCHMARK}
        self.assertEqual(difficulties, {"easy", "medium", "hard"})

        all_sql = "\n".join(item["expected_sql"] for item in SQL_BENCHMARK).upper()
        for construct in ("COUNT", "SUM", "AVG", "MIN", "MAX", "GROUP BY", "ORDER BY", "JOIN", "DENSE_RANK", "IS NULL"):
            self.assertIn(construct, all_sql)

        for item in SQL_BENCHMARK:
            self.assertTrue(item["question"].strip())
            self.assertIn("order_sensitive", item)
            valid, msg = validate_sql(item["expected_sql"], allowed_tables=ECOMMERCE_TABLES)
            self.assertTrue(valid, msg=f"Benchmark ID {item['id']} failed AST validation: {msg}")

    def test_compare_results_normalization_precision_null_dates_and_order(self):
        # Decimal/float precision tolerance + unordered comparison
        self.assertTrue(
            compare_results(
                [[Decimal("100.004"), "A"], [Decimal("50.00"), "B"]],
                [[50.0, "B"], [100.0, "A"]],
                order_sensitive=False,
            )
        )
        # Order-sensitive rejects reversed ranking rows
        self.assertFalse(
            compare_results(
                [["B", 50], ["A", 100]],
                [["A", 100], ["B", 50]],
                order_sensitive=True,
            )
        )
        # Strict NULL vs empty/zero handling
        self.assertTrue(compare_results([[None, 3]], [[None, 3]], order_sensitive=False))
        self.assertFalse(compare_results([[None, 3]], [["", 3]], order_sensitive=False))
        self.assertFalse(compare_results([[None, 3]], [[0, 3]], order_sensitive=False))

        # Date and datetime ISO string alignment
        self.assertTrue(
            compare_results(
                [[date(2024, 5, 1), datetime(2024, 5, 1, 12, 30, 0)]],
                [["2024-05-01", "2024-05-01T12:30:00"]],
                order_sensitive=True,
            )
        )

    def test_error_classification_and_full_denominator_accounting(self):
        self.assertEqual(
            classify_pipeline_error({"error": "Invalid SQL syntax: error", "sql": "SELECT FROM"}),
            "sql_generation_failure",
        )
        self.assertEqual(
            classify_pipeline_error({"clarification_needed": True, "message": "Which table?"}),
            "sql_generation_failure",
        )
        self.assertEqual(
            classify_pipeline_error({"error": "Database connection is temporarily unavailable.", "sql": "SELECT 1 FROM orders"}),
            "execution_failure",
        )
        self.assertEqual(
            classify_pipeline_error({"error": "Query timed out after 10 seconds.", "sql": "SELECT * FROM orders"}),
            "execution_failure",
        )

        cases = [
            evaluate_single_case(
                {"id": 1, "question": "Q1", "difficulty": "easy", "category": "aggregation", "order_sensitive": False},
                {"id": 1, "columns": ["c"], "expected_rows": [[10]]},
                runner=lambda q, dataset=None: {"columns": ["c"], "rows": [[10]], "sql": "SELECT 10 AS c FROM orders"},
            ),
            evaluate_single_case(
                {"id": 2, "question": "Q2", "difficulty": "medium", "category": "grouping", "order_sensitive": False},
                {"id": 2, "columns": ["c"], "expected_rows": [[20]]},
                runner=lambda q, dataset=None: {"columns": ["c"], "rows": [[99]], "sql": "SELECT 99 AS c FROM orders"},
            ),
            evaluate_single_case(
                {"id": 3, "question": "Q3", "difficulty": "hard", "category": "joins", "order_sensitive": False},
                {"id": 3, "columns": ["c"], "expected_rows": [[30]]},
                runner=lambda q, dataset=None: {"error": "Could not generate SQL."},
            ),
            evaluate_single_case(
                {"id": 4, "question": "Q4", "difficulty": "hard", "category": "date_filtering", "order_sensitive": False},
                None,
                runner=lambda q, dataset=None: {"columns": ["c"], "rows": [[40]], "sql": "SELECT 40 AS c"},
            ),
        ]
        summary = summarize_sql_results(cases, reference_count=3)
        self.assertEqual(summary["total_evaluated"], 4)
        self.assertEqual(summary["correct"], 1)
        self.assertEqual(summary["incorrect_results"], 1)
        self.assertEqual(summary["sql_generation_failures"], 1)
        self.assertEqual(summary["reference_missing"], 1)
        self.assertEqual(summary["result_accuracy_pct"], 25.0)
        self.assertEqual(summary["execution_success_pct"], 50.0)


class TestRAGBenchmarkAndEvaluator(unittest.TestCase):
    def test_rag_benchmark_has_30_valid_cases(self):
        cases = load_rag_benchmark(RAG_BENCHMARK_PATH)
        self.assertEqual(len(cases), 30)
        ids = [c["id"] for c in cases]
        self.assertEqual(ids, list(range(1, 31)))

        valid_docs = {
            p.name for p in (PROJECT_ROOT / "documents").glob("*.txt")
        }
        for c in cases:
            self.assertTrue(c["question"].strip())
            self.assertIn(c["expected_document"], valid_docs)
            self.assertTrue(c["expected_supporting_info"].strip())
            self.assertTrue(c["required_key_concepts"])

    def test_retrieval_metrics_and_deterministic_criteria_separation(self):
        chunks = [
            {"filename": "shipping_policy.txt", "chunk_id": 0, "score": 0.42},
            {"filename": "payment_policy.txt", "chunk_id": 1, "score": 0.39},
            {"filename": "return_policy.txt", "chunk_id": 0, "score": 0.61},
            {"filename": "seller_policy.txt", "chunk_id": 0, "score": 0.35},
        ]
        m_hit = compute_retrieval_metrics(chunks, "return_policy.txt")
        self.assertTrue(m_hit["recall_at_3"])
        self.assertTrue(m_hit["recall_at_5"])
        self.assertEqual(m_hit["first_relevant_rank"], 3)
        self.assertAlmostEqual(m_hit["reciprocal_rank"], 1.0 / 3.0)

        m_rank4 = compute_retrieval_metrics(chunks, "seller_policy.txt")
        self.assertFalse(m_rank4["recall_at_3"])
        self.assertTrue(m_rank4["recall_at_5"])
        self.assertEqual(m_rank4["first_relevant_rank"], 4)

        det = evaluate_deterministic_answer_criteria(
            "Customers may request a return within 30 days of receiving the product.\n\nSources:\n- return_policy.txt",
            "return_policy.txt",
            ["30 days", "receiving"],
        )
        self.assertTrue(det["citation_match"])
        self.assertEqual(det["key_concept_coverage"], 1.0)
        self.assertTrue(det["deterministic_criteria_passed"])

        summary = summarize_rag_results(
            [
                {
                    "id": 1,
                    "retrieval_status": "ok",
                    "recall_at_3": True,
                    "recall_at_5": True,
                    "reciprocal_rank": 1.0,
                    "pipeline_selected_expected_doc": True,
                    "answer_status": "generated",
                    "citation_match": True,
                    "deterministic_criteria_passed": True,
                    "key_concept_coverage": 1.0,
                    "judge_status": "judge_error",
                    "grounded_in_context": None,
                    "answer_correct": None,
                }
            ],
            vector_db_info={"vector_count": 13},
        )
        self.assertEqual(summary["retrieval"]["recall_at_5_pct"], 100.0)
        self.assertEqual(summary["answer_llm_judge"]["judge_failures"], 1)
        self.assertEqual(summary["answer_llm_judge"]["groundedness_rate_over_all_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()

