import io
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.csv_importer import (
    CSVUploadError,
    MAX_FILE_SIZE_BYTES,
    analyze_csv_stream,
    normalize_columns,
    normalize_table_name,
    sanitize_column_name,
)
from app.main import app
from app.schema_retriever import (
    calculate_relevance,
    retrieve_relevant_tables,
    select_tables_with_ambiguity_check,
)
from app.sql_generator import _uses_uploaded_dataset


class TestCSVImporterValidation(unittest.TestCase):
    def test_sanitize_column_names(self):
        self.assertEqual(sanitize_column_name("Employee ID"), "employee_id")
        self.assertEqual(sanitize_column_name("  2024 Sales ($)! "), "col_2024_sales")
        self.assertEqual(sanitize_column_name("Order"), "order_col")

    def test_reject_empty_and_duplicate_columns(self):
        with self.assertRaises(CSVUploadError):
            normalize_columns(["id", "   ", "salary"])

        with self.assertRaises(CSVUploadError):
            normalize_columns(["Total Sales", "total_sales"])

    def test_normalize_table_name_prefixed(self):
        self.assertEqual(normalize_table_name("monthly_sales.csv"), "uploaded_monthly_sales")
        self.assertEqual(normalize_table_name("customers.csv"), "uploaded_customers")
        self.assertEqual(normalize_table_name("My Report (Q1).csv"), "uploaded_my_report_q1")
        self.assertEqual(
            normalize_table_name("data.csv", custom_table_name="employees"),
            "uploaded_employees",
        )

    def test_type_inference_and_identifier_protection(self):
        csv_data = (
            "employee_id,department,salary,zip_code,hire_date,last_login,is_active,notes\n"
            "1,Engineering,120000.50,02138,2024-01-15,2024-05-01 09:30:00,true,Senior\n"
            "2,Sales,85000,10001,2023-11-20,2024-05-02T14:15:00,false,\n"
            "3,Marketing,,07030,,,true,N/A\n"
        ).encode("utf-8")

        cols, types, row_count = analyze_csv_stream(io.BytesIO(csv_data))
        self.assertEqual(
            cols,
            [
                "employee_id",
                "department",
                "salary",
                "zip_code",
                "hire_date",
                "last_login",
                "is_active",
                "notes",
            ],
        )
        self.assertEqual(
            types,
            [
                "INTEGER",
                "TEXT",
                "NUMERIC",
                "TEXT",
                "DATE",
                "TIMESTAMP",
                "BOOLEAN",
                "TEXT",
            ],
        )
        self.assertEqual(row_count, 3)

    def test_leading_zero_code_stays_text(self):
        csv_data = b"emp_code,amount\n00123,50\n00456,75\n"
        cols, types, row_count = analyze_csv_stream(io.BytesIO(csv_data))
        self.assertEqual(cols, ["emp_code", "amount"])
        self.assertEqual(types, ["TEXT", "INTEGER"])
        self.assertEqual(row_count, 2)

    def test_reject_malformed_csv_and_header_only(self):
        malformed = b"a,b,c\n1,2\n"
        with self.assertRaises(CSVUploadError):
            analyze_csv_stream(io.BytesIO(malformed))

        header_only = b"a,b,c\n"
        with self.assertRaises(CSVUploadError):
            analyze_csv_stream(io.BytesIO(header_only))


class TestUploadEndpoint(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_reject_non_csv_extension(self):
        resp = self.client.post(
            "/upload-csv",
            files={"file": ("payload.txt", b"a,b\n1,2\n", "text/plain")},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn(".csv", resp.json()["detail"])

    def test_reject_empty_csv(self):
        resp = self.client.post(
            "/upload-csv",
            files={"file": ("empty.csv", b"", "text/csv")},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("empty", resp.json()["detail"].lower())

    def test_reject_binary_csv(self):
        resp = self.client.post(
            "/upload-csv",
            files={"file": ("bad.csv", b"col1,col2\n\x00\x01,2\n", "text/csv")},
        )
        self.assertEqual(resp.status_code, 400)

    def test_reject_oversized_csv(self):
        oversized = b"a,b\n" + b"1,2\n" * (MAX_FILE_SIZE_BYTES // 4 + 100)
        resp = self.client.post(
            "/upload-csv",
            files={"file": ("big.csv", oversized, "text/csv")},
        )
        self.assertEqual(resp.status_code, 413)

    def test_missing_ingest_password_returns_503_without_secret(self):
        with patch.dict(os.environ, {"DB_INGEST_PASSWORD": ""}, clear=False):
            resp = self.client.post(
                "/upload-csv",
                files={"file": ("employees.csv", b"employee_id,department,salary\n1,Eng,100000\n", "text/csv")},
            )
            self.assertEqual(resp.status_code, 503)
            self.assertIn("DB_INGEST_PASSWORD", resp.json()["detail"])

    def test_successful_ingestion_flow_with_mocked_db(self):
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_cursor.fetchone.return_value = None  # table does not exist yet

        with patch("app.csv_importer.get_ingest_connection", return_value=mock_conn), patch(
            "app.csv_importer.execute_values"
        ) as mock_exec_values, patch(
            "app.csv_importer.sql.Composed.as_string",
            return_value='INSERT INTO "uploaded"."uploaded_employees" VALUES %s',
        ):
            csv_bytes = (
                b"employee_id,department,salary\n"
                b"1,Engineering,120000\n"
                b"2,Engineering,110000\n"
                b"3,Sales,90000\n"
            )
            resp = self.client.post(
                "/upload-csv",
                files={"file": ("employees.csv", csv_bytes, "text/csv")},
            )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(body["table_name"], "uploaded_employees")
        self.assertEqual(body["rows_imported"], 3)
        self.assertEqual(
            body["columns"],
            [
                {"name": "employee_id", "type": "INTEGER"},
                {"name": "department", "type": "TEXT"},
                {"name": "salary", "type": "INTEGER"},
            ],
        )
        mock_conn.commit.assert_called_once()
        mock_exec_values.assert_called_once()

    def test_duplicate_table_returns_409_and_rolls_back(self):
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_cursor.fetchone.return_value = (1,)  # table already exists

        with patch("app.csv_importer.get_ingest_connection", return_value=mock_conn):
            resp = self.client.post(
                "/upload-csv",
                files={"file": ("employees.csv", b"employee_id,salary\n1,100\n", "text/csv")},
            )

        self.assertEqual(resp.status_code, 409)
        mock_conn.rollback.assert_called_once()
        mock_conn.commit.assert_not_called()


class TestSchemaRetrievalAndSQLSelection(unittest.TestCase):
    def setUp(self):
        self.mock_schema = {
            "categories": {
                "schema": "public",
                "columns": [{"name": "category_id", "type": "integer"}, {"name": "category_name", "type": "character varying"}],
                "primary_keys": ["category_id"],
                "foreign_keys": [],
                "row_count": 10,
            },
            "order_items": {
                "schema": "public",
                "columns": [{"name": "order_item_id", "type": "integer"}, {"name": "quantity", "type": "integer"}, {"name": "unit_price", "type": "numeric"}],
                "primary_keys": ["order_item_id"],
                "foreign_keys": [],
                "row_count": 100,
            },
            "payments": {
                "schema": "public",
                "columns": [{"name": "payment_id", "type": "integer"}, {"name": "amount", "type": "numeric"}, {"name": "payment_status", "type": "character varying"}],
                "primary_keys": ["payment_id"],
                "foreign_keys": [],
                "row_count": 100,
            },
            "products": {
                "schema": "public",
                "columns": [{"name": "product_id", "type": "integer"}, {"name": "product_name", "type": "character varying"}],
                "primary_keys": ["product_id"],
                "foreign_keys": [],
                "row_count": 50,
            },
            "uploaded_employees": {
                "schema": "uploaded",
                "columns": [
                    {"name": "employee_id", "type": "integer"},
                    {"name": "department", "type": "text"},
                    {"name": "salary", "type": "integer"},
                ],
                "primary_keys": [],
                "foreign_keys": [],
                "row_count": 5,
            },
            "uploaded_monthly_sales": {
                "schema": "uploaded",
                "columns": [
                    {"name": "month", "type": "text"},
                    {"name": "sales_revenue", "type": "numeric"},
                ],
                "primary_keys": [],
                "foreign_keys": [],
                "row_count": 12,
            },
        }

    def test_uploaded_employees_retrieval(self):
        with patch("app.schema_retriever.inspect_database", return_value=self.mock_schema):
            res1 = retrieve_relevant_tables("What is the average salary?")
            self.assertEqual(list(res1.keys()), ["uploaded_employees"])
            self.assertTrue(_uses_uploaded_dataset(res1))

            res2 = retrieve_relevant_tables("Which department has the highest average salary?")
            self.assertEqual(list(res2.keys()), ["uploaded_employees"])
            self.assertTrue(_uses_uploaded_dataset(res2))

    def test_uploaded_monthly_sales_vs_ecommerce(self):
        with patch("app.schema_retriever.inspect_database", return_value=self.mock_schema):
            res_uploaded = retrieve_relevant_tables("What is the total sales revenue?")
            self.assertEqual(list(res_uploaded.keys()), ["uploaded_monthly_sales"])
            self.assertTrue(_uses_uploaded_dataset(res_uploaded))

            res_ecom = retrieve_relevant_tables("What is the total revenue from product sales?")
            self.assertIn("products", res_ecom)
            self.assertIn("order_items", res_ecom)
            self.assertFalse(_uses_uploaded_dataset(res_ecom))

    def test_multi_uploaded_indian_datasets_and_ambiguity(self):
        multi_schema = {
            "categories": self.mock_schema["categories"],
            "order_items": self.mock_schema["order_items"],
            "payments": self.mock_schema["payments"],
            "products": self.mock_schema["products"],
            "customers": {
                "schema": "public",
                "columns": [
                    {"name": "customer_id", "type": "integer"},
                    {"name": "state", "type": "character varying"},
                ],
                "primary_keys": ["customer_id"],
                "foreign_keys": [],
                "row_count": 200,
            },
            "orders": {
                "schema": "public",
                "columns": [
                    {"name": "order_id", "type": "integer"},
                    {"name": "status", "type": "character varying"},
                ],
                "primary_keys": ["order_id"],
                "foreign_keys": [],
                "row_count": 1000,
            },
            "uploaded_indian_employees": {
                "schema": "uploaded",
                "columns": [
                    {"name": "employee_id", "type": "integer"},
                    {"name": "employee_name", "type": "text"},
                    {"name": "department", "type": "text"},
                    {"name": "city", "type": "text"},
                    {"name": "monthly_salary", "type": "integer"},
                ],
                "primary_keys": [],
                "foreign_keys": [],
                "row_count": 10,
            },
            "uploaded_indian_customers": {
                "schema": "uploaded",
                "columns": [
                    {"name": "customer_id", "type": "integer"},
                    {"name": "customer_name", "type": "text"},
                    {"name": "city", "type": "text"},
                    {"name": "state", "type": "text"},
                ],
                "primary_keys": [],
                "foreign_keys": [],
                "row_count": 10,
            },
            "uploaded_indian_sales": {
                "schema": "uploaded",
                "columns": [
                    {"name": "sale_id", "type": "integer"},
                    {"name": "product_name", "type": "text"},
                    {"name": "revenue", "type": "numeric"},
                    {"name": "profit", "type": "numeric"},
                ],
                "primary_keys": [],
                "foreign_keys": [],
                "row_count": 10,
            },
        }
        with patch("app.schema_retriever.inspect_database", return_value=multi_schema):
            self.assertEqual(
                list(retrieve_relevant_tables("What is the average monthly salary?").keys()),
                ["uploaded_indian_employees"],
            )
            self.assertEqual(
                list(retrieve_relevant_tables("Which department has the highest average salary?").keys()),
                ["uploaded_indian_employees"],
            )
            self.assertEqual(
                list(retrieve_relevant_tables("Which state has the most customers?").keys()),
                ["uploaded_indian_customers"],
            )
            self.assertEqual(
                list(retrieve_relevant_tables("What is the total revenue?").keys()),
                ["uploaded_indian_sales"],
            )
            self.assertEqual(
                list(retrieve_relevant_tables("Which product generated the highest profit?").keys()),
                ["uploaded_indian_sales"],
            )
            ecom_orders = retrieve_relevant_tables("How many orders were placed?")
            self.assertIn("orders", ecom_orders)
            self.assertFalse(_uses_uploaded_dataset(ecom_orders))
            ambig = select_tables_with_ambiguity_check("How many records are in each city?")
            self.assertTrue(ambig["ambiguous"])
            self.assertEqual(
                set(ambig["candidate_tables"]),
                {"uploaded_indian_employees", "uploaded_indian_customers"},
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)

