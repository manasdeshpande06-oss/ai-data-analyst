from fastapi import APIRouter, HTTPException, Query
from decimal import Decimal
from datetime import date, datetime

from app.sql_executor import execute_sql

router = APIRouter()


def run_dashboard_query(sql):
    result = execute_sql(sql)

    if "error" in result:
        raise HTTPException(status_code=500, detail=result["error"])

    columns = result["columns"]
    rows = result["rows"]

    data = []

    for row in rows:
        item = {}

        for column, value in zip(columns, row):
            if isinstance(value, Decimal):
                value = float(value)
            elif isinstance(value, (date, datetime)):
                value = value.isoformat()

            item[column] = value

        data.append(item)

    return data


@router.get("/dashboard/summary")
def dashboard_summary():
    sql = """
        WITH order_totals AS (
            SELECT
                order_id,
                SUM(
                    quantity * unit_price
                    - COALESCE(discount_amount, 0)
                ) AS order_revenue
            FROM order_items
            GROUP BY order_id
        )
        SELECT
            COALESCE(
                (SELECT SUM(order_revenue) FROM order_totals),
                0
            ) AS total_revenue,

            (SELECT COUNT(*) FROM orders) AS total_orders,

            (SELECT COUNT(*) FROM customers) AS total_customers,

            (SELECT COUNT(*) FROM returns) AS total_refunds,

            (
                SELECT COALESCE(SUM(refund_amount), 0)
                FROM returns
            ) AS total_refund_amount,

            COALESCE(
                (SELECT AVG(order_revenue) FROM order_totals),
                0
            ) AS average_order_value;
    """

    return run_dashboard_query(sql)[0]

@router.get("/dashboard/revenue-trend")
def revenue_trend():
    sql = """
        SELECT
            TO_CHAR(DATE_TRUNC('month', o.order_date), 'Mon YYYY') AS month,
            DATE_TRUNC('month', o.order_date) AS month_sort,
            SUM(
                oi.quantity * oi.unit_price
                - COALESCE(oi.discount_amount, 0)
            ) AS revenue
        FROM orders o
        JOIN order_items oi ON o.order_id = oi.order_id
        GROUP BY DATE_TRUNC('month', o.order_date)
        ORDER BY month_sort;
    """

    return run_dashboard_query(sql)


@router.get("/dashboard/top-products")
def top_products(limit: int = Query(default=5, ge=1, le=50)):
    sql = f"""
        SELECT
            p.product_name,
            SUM(
                oi.quantity * oi.unit_price
                - COALESCE(oi.discount_amount, 0)
            ) AS revenue
        FROM order_items oi
        JOIN products p ON oi.product_id = p.product_id
        GROUP BY p.product_id, p.product_name
        ORDER BY revenue DESC
        LIMIT {limit};
    """

    return run_dashboard_query(sql)


@router.get("/dashboard/order-analytics")
def order_analytics():
    sql = """
        SELECT
            status,
            COUNT(*) AS order_count
        FROM orders
        GROUP BY status
        ORDER BY order_count DESC;
    """

    return run_dashboard_query(sql)


@router.get("/dashboard/refund-analytics")
def refund_analytics():
    sql = """
        SELECT
            COALESCE(reason, 'Unknown') AS reason,
            COUNT(*) AS return_count,
            COALESCE(SUM(refund_amount), 0) AS refund_amount
        FROM returns
        GROUP BY COALESCE(reason, 'Unknown')
        ORDER BY return_count DESC;
    """

    return run_dashboard_query(sql)


@router.get("/system/info")
def system_info():
    database = run_dashboard_query("SELECT 1 AS connected;")

    return {
        "backend": "FastAPI",
        "status": "running",
        "database": "PostgreSQL",
        "database_status": (
            "connected" if database[0]["connected"] == 1 else "disconnected"
        )
    }
