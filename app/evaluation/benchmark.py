
SQL_BENCHMARK = [
    {
        "id": 1,
        "question": "What is the total revenue from product sales?",
        "expected_sql": """
            SELECT SUM(quantity * unit_price) AS total_revenue
            FROM order_items
        """
    },
    {
        "id": 2,
        "question": "How many orders are there?",
        "expected_sql": """
            SELECT COUNT(DISTINCT order_id) AS total_orders
            FROM orders
        """
    },
    {
        "id": 3,
        "question": "What is the average order value?",
        "expected_sql": """
            SELECT AVG(order_total) AS average_order_value
            FROM (
                SELECT order_id,
                       SUM(quantity * unit_price) AS order_total
                FROM order_items
                GROUP BY order_id
            ) AS order_totals
        """
    },
    {
        "id": 4,
        "question": "Show the top 5 products by revenue.",
        "expected_sql": """
            SELECT p.product_name,
                   SUM(oi.quantity * oi.unit_price) AS revenue
            FROM order_items oi
            JOIN products p ON oi.product_id = p.product_id
            GROUP BY p.product_id, p.product_name
            ORDER BY revenue DESC
            LIMIT 5
        """
    },
    {
        "id": 5,
        "question": "How many orders are there for each order status?",
        "expected_sql": """
            SELECT status, COUNT(*) AS order_count
            FROM orders
            GROUP BY status
            ORDER BY order_count DESC
        """
    },
    {
        "id": 6,
        "question": "Which 5 products have the highest number of returns?",
        "expected_sql": """
            SELECT p.product_name,
                   COUNT(r.return_id) AS return_count
            FROM returns r
            JOIN products p ON r.product_id = p.product_id
            GROUP BY p.product_id, p.product_name
            ORDER BY return_count DESC
            LIMIT 5
        """
    },
    {
        "id": 7,
        "question": "How much refund amount was issued for each return reason?",
        "expected_sql": """
            SELECT reason,
                   SUM(refund_amount) AS total_refund
            FROM returns
            GROUP BY reason
            ORDER BY total_refund DESC
        """
    },
    {
        "id": 8,
        "question": "How many customers are registered in each state?",
        "expected_sql": """
            SELECT state,
                   COUNT(DISTINCT customer_id) AS customer_count
            FROM customers
            GROUP BY state
            ORDER BY customer_count DESC
        """
    },
    {
        "id": 9,
        "question": "What is the total revenue generated in each product category?",
        "expected_sql": """
            SELECT c.category_name,
                   SUM(oi.quantity * oi.unit_price) AS revenue
            FROM order_items oi
            JOIN products p ON oi.product_id = p.product_id
            JOIN categories c ON p.category_id = c.category_id
            GROUP BY c.category_id, c.category_name
            ORDER BY revenue DESC
        """
    },
    {
        "id": 10,
        "question": "How many payments are there for each payment status?",
        "expected_sql": """
            SELECT payment_status,
                   COUNT(*) AS payment_count
            FROM payments
            GROUP BY payment_status
            ORDER BY payment_count DESC
        """
    }
]
