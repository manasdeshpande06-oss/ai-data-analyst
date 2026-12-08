"""Phase 4 tests for column-wide CSV date inference, date-aware SQL AST rules, and insights."""

import io
import os
import sys
import unittest
import uuid
from datetime import date, datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

from app.auth import get_auth_connection  # noqa: E402
from app.csv_importer import (  # noqa: E402
    _iter_converted_batches,
    analyze_csv_stream_with_formats,
    ingest_csv_file,
)
from app.insight_generator import generate_insights  # noqa: E402
from app.query_pipeline import run_query_pipeline  # noqa: E402
from app.result_analyzer import calculate_result_facts  # noqa: E402
from app.schema_inspector import invalidate_schema_cache  # noqa: E402
from app.schema_retriever import format_schema_for_llm  # noqa: E402
from app.sql_validator import validate_sql  # noqa: E402


class TestColumnWideCSVDateInference(unittest.TestCase):
    def _parse_csv(self, text: str):
        buf = io.BytesIO(text.encode("utf-8"))
        cols, col_types, row_count, families = analyze_csv_stream_with_formats(buf)
        batches = list(_iter_converted_batches(buf, col_types, len(cols), date_families=families))
        rows = [row for batch in batches for row in batch]
        return cols, col_types, families, rows

    def test_unambiguous_mm_dd_yyyy_and_empty_values(self):
        csv_text = (
            "order_id,order_date,amount,zip_code\n"
            "CA-001,03/04/2017,100.50,02115\n"
            "CA-002,11/13/2017,250.00,07302\n"
            "CA-003,,75.25,10001\n"
        )
        cols, types, families, rows = self._parse_csv(csv_text)
        self.assertEqual(types, ["TEXT", "DATE", "NUMERIC", "TEXT"])
        self.assertEqual(families[1], "MDY_SLASH")
        self.assertEqual(rows[0][1], date(2017, 3, 4))
        self.assertEqual(rows[1][1], date(2017, 11, 13))
        self.assertIsNone(rows[2][1])
        self.assertEqual(rows[0][3], "02115")

    def test_unambiguous_dd_mm_yyyy(self):
        csv_text = (
            "event_id,event_date\n"
            "1,03/04/2017\n"
            "2,25/12/2017\n"
        )
        _, types, families, rows = self._parse_csv(csv_text)
        self.assertEqual(types, ["INTEGER", "DATE"])
        self.assertEqual(families[1], "DMY_SLASH")
        self.assertEqual(rows[0][1], date(2017, 4, 3))
        self.assertEqual(rows[1][1], date(2017, 12, 25))

    def test_iso_and_named_formats_and_mixed_date_timestamp(self):
        csv_text = (
            "id,iso_d,slash_d,mon_d,ts,mixed_ts\n"
            "1,2024-01-15,2024/01/15,15-Jan-2024,2024-01-15 10:30:00,2024-01-15\n"
            "2,2024-02-20,2024/02/20,20-Feb-2024,2024-02-20T14:45:00Z,2024-02-20 09:15:00\n"
        )
        _, types, _, rows = self._parse_csv(csv_text)
        self.assertEqual(types, ["INTEGER", "DATE", "DATE", "DATE", "TIMESTAMP", "TIMESTAMP"])
        self.assertEqual(rows[0][1], date(2024, 1, 15))
        self.assertEqual(rows[0][3], date(2024, 1, 15))
        self.assertEqual(rows[0][5], datetime(2024, 1, 15, 0, 0, 0))
        self.assertEqual(rows[1][5], datetime(2024, 2, 20, 9, 15, 0))

    def test_ambiguous_or_conflicting_dates_stay_text(self):
        ambiguous_only = (
            "id,ambig_date\n"
            "1,03/04/2017\n"
            "2,05/06/2017\n"
        )
        _, types_ambig, families_ambig, rows_ambig = self._parse_csv(ambiguous_only)
        self.assertEqual(types_ambig[1], "TEXT")
        self.assertIsNone(families_ambig[1])
        self.assertEqual(rows_ambig[0][1], "03/04/2017")

        conflicting = (
            "id,conflict_date\n"
            "1,11/13/2017\n"
            "2,25/12/2017\n"
        )
        _, types_conf, _, _ = self._parse_csv(conflicting)
        self.assertEqual(types_conf[1], "TEXT")


class TestSQLValidationSchemaAndInsights(unittest.TestCase):
    def test_validator_catches_undefined_alias_missing_from_and_bad_date_ops(self):
        col_types = {"order_date": "date", "sales": "numeric", "ship_ts": "timestamp without time zone"}
        allowed = {"uploaded_u_deadbeef_superstore"}

        ok_alias, msg_alias = validate_sql(
            "SELECT s.sales FROM uploaded.uploaded_u_deadbeef_superstore",
            allowed_tables=allowed,
            column_types=col_types,
        )
        self.assertFalse(ok_alias)
        self.assertIn("Undefined table or alias 's'", msg_alias)

        ok_from, msg_from = validate_sql(
            "SELECT SUM(sales)",
            allowed_tables=allowed,
            column_types=col_types,
        )
        self.assertFalse(ok_from)
        self.assertIn("FROM", msg_from)

        ok_cast, msg_cast = validate_sql(
            "SELECT AVG(order_date::numeric) FROM uploaded.uploaded_u_deadbeef_superstore",
            allowed_tables=allowed,
            column_types=col_types,
        )
        self.assertFalse(ok_cast)
        self.assertIn("EXTRACT()", msg_cast)

        ok_sub, msg_sub = validate_sql(
            "SELECT SUBSTR(order_date, 1, 4), SUM(sales) FROM uploaded.uploaded_u_deadbeef_superstore GROUP BY 1",
            allowed_tables=allowed,
            column_types=col_types,
        )
        self.assertFalse(ok_sub)
        self.assertIn("SUBSTR()", msg_sub)

        ok_valid, _ = validate_sql(
            """
            SELECT EXTRACT(YEAR FROM t.order_date) AS yr, SUM(t.sales) AS total_sales
            FROM uploaded.uploaded_u_deadbeef_superstore AS t
            WHERE t.order_date BETWEEN DATE '2017-01-01' AND DATE '2017-12-31'
            GROUP BY EXTRACT(YEAR FROM t.order_date)
            ORDER BY yr
            """,
            allowed_tables=allowed,
            column_types=col_types,
        )
        self.assertTrue(ok_valid)

    def test_schema_formatter_includes_date_type_hints(self):
        schema = {
            "uploaded_u_12345678_superstore": {
                "schema": "uploaded",
                "columns": [
                    {"name": "order_date", "type": "date"},
                    {"name": "legacy_date", "type": "text"},
                    {"name": "sales", "type": "numeric"},
                ],
                "primary_keys": [],
                "foreign_keys": [],
            }
        }
        text = format_schema_for_llm(schema)
        self.assertIn("TABLE: uploaded.uploaded_u_12345678_superstore", text)
        self.assertIn("never cast to numeric or use SUBSTR", text)
        self.assertIn("stored as TEXT, not native DATE", text)

    def test_insights_focus_on_requested_profit_metric_and_clean_single_row_copy(self):
        cols = ["category", "total_sales", "total_profit"]
        rows = [
            ("Furniture", 50000.0, 2000.0),
            ("Technology", 40000.0, 12000.0),
            ("Office Supplies", 30000.0, 6000.0),
        ]
        facts = calculate_result_facts(cols, rows, question="Rank all categories by profit")
        self.assertEqual(facts["focus_metric"], "total_profit")
        self.assertEqual(facts["top_3"][0]["category"], "Technology")
        insights = generate_insights("Rank all categories by profit", facts)
        self.assertIn("Technology has the highest total profit", insights)
        self.assertNotIn("across 1 returned rows", insights.lower())

        single_winner_facts = calculate_result_facts(
            cols,
            [("Technology", 40000.0, 12000.0)],
            question="Which category has the highest profit?",
        )
        single_insights = generate_insights("Which category has the highest profit?", single_winner_facts)
        self.assertIn("Technology", single_insights)
        self.assertNotIn("1 returned rows", single_insights)
        self.assertNotIn("across 1 groups", single_insights)

        year_facts = calculate_result_facts(
            ["order_year", "total_sales"],
            [(2017, 1800.0), (2018, 3000.0)],
            question="What is the total sales by order year?",
        )
        self.assertEqual(year_facts["focus_metric"], "total_sales")
        year_insights = generate_insights("What is the total sales by order year?", year_facts)
        self.assertIn("2018 has the highest total sales", year_insights)
        self.assertNotIn("4,035", year_insights)

    def test_datetime_and_date_categories_serialize_cleanly_for_insights(self):
        from datetime import date, datetime, timedelta, timezone
        from decimal import Decimal
        from app.insight_generator import generate_insights
        from app.result_analyzer import calculate_result_facts

        ist = timezone(timedelta(seconds=19800))
        facts = calculate_result_facts(
            ["month", "total_sales"],
            [
                (datetime(2017, 3, 1, 0, 0, tzinfo=ist), Decimal("600.00")),
                (date(2018, 2, 1), Decimal("1800.00")),
            ],
            question="Show monthly sales trends.",
        )
        self.assertEqual(facts["top_3"][0]["category"], "2018-02-01")
        self.assertEqual(facts["top_3"][1]["category"], "2017-03-01")
        insights = generate_insights("Show monthly sales trends.", facts)
        self.assertIn("2018-02-01 has the highest total sales at 1,800.00", insights)


if __name__ == "__main__":
    unittest.main()

