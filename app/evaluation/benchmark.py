"""Text-to-SQL evaluation benchmark suite for the Datrix e-commerce schema."""

SQL_BENCHMARK = [
    {
        "id": 1,
        "question": "What is the total revenue from product sales?",
        "difficulty": "easy",
        "category": "aggregation",
        "sql_features": ["SUM", "arithmetic"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT SUM(quantity * unit_price) AS total_revenue
            FROM order_items
        """,
    },
    {
        "id": 2,
        "question": "How many orders are there?",
        "difficulty": "easy",
        "category": "aggregation",
        "sql_features": ["COUNT", "DISTINCT"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT COUNT(DISTINCT order_id) AS total_orders
            FROM orders
        """,
    },
    {
        "id": 3,
        "question": "What is the average order value?",
        "difficulty": "medium",
        "category": "multi_step",
        "sql_features": ["AVG", "SUM", "GROUP BY", "subquery"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT AVG(order_total) AS average_order_value
            FROM (
                SELECT order_id,
                       SUM(quantity * unit_price) AS order_total
                FROM order_items
                GROUP BY order_id
            ) AS order_totals
        """,
    },
    {
        "id": 4,
        "question": "Show the top 5 products by revenue.",
        "difficulty": "medium",
        "category": "ranking",
        "sql_features": ["SUM", "JOIN", "GROUP BY", "ORDER BY", "LIMIT"],
        "order_sensitive": True,
        "expected_sql": """
            SELECT p.product_name,
                   SUM(oi.quantity * oi.unit_price) AS revenue
            FROM order_items oi
            JOIN products p ON oi.product_id = p.product_id
            GROUP BY p.product_id, p.product_name
            ORDER BY revenue DESC
            LIMIT 5
        """,
    },
    {
        "id": 5,
        "question": "How many orders are there for each order status?",
        "difficulty": "easy",
        "category": "grouping",
        "sql_features": ["COUNT", "GROUP BY", "ORDER BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT status, COUNT(*) AS order_count
            FROM orders
            GROUP BY status
            ORDER BY order_count DESC
        """,
    },
    {
        "id": 6,
        "question": "Which 5 products have the highest number of returns?",
        "difficulty": "medium",
        "category": "ranking",
        "sql_features": ["COUNT", "JOIN", "GROUP BY", "ORDER BY", "LIMIT"],
        "order_sensitive": True,
        "expected_sql": """
            SELECT p.product_name,
                   COUNT(r.return_id) AS return_count
            FROM returns r
            JOIN products p ON r.product_id = p.product_id
            GROUP BY p.product_id, p.product_name
            ORDER BY return_count DESC
            LIMIT 5
        """,
    },
    {
        "id": 7,
        "question": "How much refund amount was issued for each return reason?",
        "difficulty": "easy",
        "category": "grouping",
        "sql_features": ["SUM", "GROUP BY", "ORDER BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT reason,
                   SUM(refund_amount) AS total_refund
            FROM returns
            GROUP BY reason
            ORDER BY total_refund DESC
        """,
    },
    {
        "id": 8,
        "question": "How many customers are registered in each state?",
        "difficulty": "easy",
        "category": "grouping",
        "sql_features": ["COUNT", "DISTINCT", "GROUP BY", "ORDER BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT state,
                   COUNT(DISTINCT customer_id) AS customer_count
            FROM customers
            GROUP BY state
            ORDER BY customer_count DESC
        """,
    },
    {
        "id": 9,
        "question": "What is the total revenue generated in each product category?",
        "difficulty": "medium",
        "category": "joins",
        "sql_features": ["SUM", "multi_join", "GROUP BY", "ORDER BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT c.category_name,
                   SUM(oi.quantity * oi.unit_price) AS revenue
            FROM order_items oi
            JOIN products p ON oi.product_id = p.product_id
            JOIN categories c ON p.category_id = c.category_id
            GROUP BY c.category_id, c.category_name
            ORDER BY revenue DESC
        """,
    },
    {
        "id": 10,
        "question": "How many payments are there for each payment status?",
        "difficulty": "easy",
        "category": "grouping",
        "sql_features": ["COUNT", "GROUP BY", "ORDER BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT payment_status,
                   COUNT(*) AS payment_count
            FROM payments
            GROUP BY payment_status
            ORDER BY payment_count DESC
        """,
    },
    {
        "id": 11,
        "question": "How many customers are registered in total?",
        "difficulty": "easy",
        "category": "aggregation",
        "sql_features": ["COUNT", "DISTINCT"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT COUNT(DISTINCT customer_id) AS total_customers
            FROM customers
        """,
    },
    {
        "id": 12,
        "question": "What are the minimum and maximum product prices?",
        "difficulty": "easy",
        "category": "aggregation",
        "sql_features": ["MIN", "MAX"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT MIN(price) AS min_price,
                   MAX(price) AS max_price
            FROM products
        """,
    },
    {
        "id": 13,
        "question": "What is the total number of units sold across all orders?",
        "difficulty": "easy",
        "category": "aggregation",
        "sql_features": ["SUM"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT SUM(quantity) AS total_units_sold
            FROM order_items
        """,
    },
    {
        "id": 14,
        "question": "How many shipments have not been delivered yet (where delivered_date is null)?",
        "difficulty": "easy",
        "category": "null_handling",
        "sql_features": ["COUNT", "IS NULL"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT COUNT(*) AS undelivered_shipments
            FROM shipments
            WHERE delivered_date IS NULL
        """,
    },
    {
        "id": 15,
        "question": "What is the average product rating across all reviews?",
        "difficulty": "easy",
        "category": "aggregation",
        "sql_features": ["AVG"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT AVG(rating) AS average_rating
            FROM reviews
        """,
    },
    {
        "id": 16,
        "question": "What is the total shipping cost across all shipments?",
        "difficulty": "easy",
        "category": "aggregation",
        "sql_features": ["SUM"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT SUM(shipping_cost) AS total_shipping_cost
            FROM shipments
        """,
    },
    {
        "id": 17,
        "question": "What is the total completed payment amount for each payment method?",
        "difficulty": "medium",
        "category": "grouping",
        "sql_features": ["SUM", "WHERE", "GROUP BY", "ORDER BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT payment_method,
                   SUM(amount) AS total_amount
            FROM payments
            WHERE payment_status = 'Completed'
            GROUP BY payment_method
            ORDER BY total_amount DESC
        """,
    },
    {
        "id": 18,
        "question": "How many shipments were handled by each courier and what is the average shipping cost for each courier?",
        "difficulty": "medium",
        "category": "grouping",
        "sql_features": ["COUNT", "AVG", "GROUP BY", "ORDER BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT courier,
                   COUNT(*) AS shipment_count,
                   AVG(shipping_cost) AS avg_shipping_cost
            FROM shipments
            GROUP BY courier
            ORDER BY shipment_count DESC
        """,
    },
    {
        "id": 19,
        "question": "How many orders were placed in each year ordered from earliest to latest?",
        "difficulty": "medium",
        "category": "date_filtering",
        "sql_features": ["EXTRACT", "COUNT", "GROUP BY", "ORDER BY"],
        "order_sensitive": True,
        "expected_sql": """
            SELECT EXTRACT(YEAR FROM order_date)::INT AS order_year,
                   COUNT(DISTINCT order_id) AS order_count
            FROM orders
            GROUP BY order_year
            ORDER BY order_year ASC
        """,
    },
    {
        "id": 20,
        "question": "What is the total product sales revenue generated in 2024?",
        "difficulty": "medium",
        "category": "date_filtering",
        "sql_features": ["SUM", "JOIN", "date_range"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT SUM(oi.quantity * oi.unit_price) AS revenue_2024
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.order_id
            WHERE o.order_date >= TIMESTAMP '2024-01-01 00:00:00'
              AND o.order_date < TIMESTAMP '2025-01-01 00:00:00'
        """,
    },
    {
        "id": 21,
        "question": "Show the monthly order count for 2024 ordered chronologically.",
        "difficulty": "medium",
        "category": "date_filtering",
        "sql_features": ["DATE_TRUNC", "TO_CHAR", "COUNT", "GROUP BY", "ORDER BY"],
        "order_sensitive": True,
        "expected_sql": """
            SELECT TO_CHAR(DATE_TRUNC('month', order_date), 'YYYY-MM') AS order_month,
                   COUNT(DISTINCT order_id) AS order_count
            FROM orders
            WHERE order_date >= TIMESTAMP '2024-01-01 00:00:00'
              AND order_date < TIMESTAMP '2025-01-01 00:00:00'
            GROUP BY DATE_TRUNC('month', order_date)
            ORDER BY DATE_TRUNC('month', order_date) ASC
        """,
    },
    {
        "id": 22,
        "question": "How many customers signed up in each year ordered chronologically?",
        "difficulty": "medium",
        "category": "date_filtering",
        "sql_features": ["EXTRACT", "COUNT", "GROUP BY", "ORDER BY"],
        "order_sensitive": True,
        "expected_sql": """
            SELECT EXTRACT(YEAR FROM signup_date)::INT AS signup_year,
                   COUNT(DISTINCT customer_id) AS customer_count
            FROM customers
            GROUP BY signup_year
            ORDER BY signup_year ASC
        """,
    },
    {
        "id": 23,
        "question": "What is the average delivery time in days for delivered shipments where delivered_date is not null?",
        "difficulty": "medium",
        "category": "null_handling",
        "sql_features": ["AVG", "date_diff", "IS NOT NULL"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT AVG(delivered_date - shipped_date) AS avg_delivery_days
            FROM shipments
            WHERE delivered_date IS NOT NULL
        """,
    },
    {
        "id": 24,
        "question": "Show the number of returns and total refund amount for each return status.",
        "difficulty": "medium",
        "category": "grouping",
        "sql_features": ["COUNT", "SUM", "GROUP BY", "ORDER BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT return_status,
                   COUNT(*) AS return_count,
                   SUM(refund_amount) AS total_refund
            FROM returns
            GROUP BY return_status
            ORDER BY return_count DESC
        """,
    },
    {
        "id": 25,
        "question": "What is the average review rating for each product category?",
        "difficulty": "medium",
        "category": "joins",
        "sql_features": ["AVG", "multi_join", "GROUP BY", "ORDER BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT c.category_name,
                   AVG(r.rating) AS avg_rating
            FROM reviews r
            JOIN products p ON r.product_id = p.product_id
            JOIN categories c ON p.category_id = c.category_id
            GROUP BY c.category_id, c.category_name
            ORDER BY avg_rating DESC
        """,
    },
    {
        "id": 26,
        "question": "Which 5 sellers generated the highest total product sales revenue?",
        "difficulty": "medium",
        "category": "ranking",
        "sql_features": ["SUM", "multi_join", "GROUP BY", "ORDER BY", "LIMIT"],
        "order_sensitive": True,
        "expected_sql": """
            SELECT s.seller_name,
                   SUM(oi.quantity * oi.unit_price) AS total_revenue
            FROM order_items oi
            JOIN products p ON oi.product_id = p.product_id
            JOIN sellers s ON p.seller_id = s.seller_id
            GROUP BY s.seller_id, s.seller_name
            ORDER BY total_revenue DESC
            LIMIT 5
        """,
    },
    {
        "id": 27,
        "question": "How many products are in each category and what is the average product price per category?",
        "difficulty": "medium",
        "category": "joins",
        "sql_features": ["LEFT JOIN", "COUNT", "AVG", "GROUP BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT c.category_name,
                   COUNT(p.product_id) AS product_count,
                   AVG(p.price) AS avg_price
            FROM categories c
            LEFT JOIN products p ON c.category_id = p.category_id
            GROUP BY c.category_id, c.category_name
            ORDER BY product_count DESC
        """,
    },
    {
        "id": 28,
        "question": "What is the total discount amount on order items for each product category?",
        "difficulty": "medium",
        "category": "joins",
        "sql_features": ["SUM", "multi_join", "GROUP BY", "ORDER BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT c.category_name,
                   SUM(oi.discount_amount) AS total_discount
            FROM order_items oi
            JOIN products p ON oi.product_id = p.product_id
            JOIN categories c ON p.category_id = c.category_id
            GROUP BY c.category_id, c.category_name
            ORDER BY total_discount DESC
        """,
    },
    {
        "id": 29,
        "question": "How many orders were placed between January 1, 2025 and March 31, 2025?",
        "difficulty": "medium",
        "category": "date_filtering",
        "sql_features": ["COUNT", "DISTINCT", "date_range"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT COUNT(DISTINCT order_id) AS q1_2025_orders
            FROM orders
            WHERE order_date >= TIMESTAMP '2025-01-01 00:00:00'
              AND order_date < TIMESTAMP '2025-04-01 00:00:00'
        """,
    },
    {
        "id": 30,
        "question": "Which 3 customer states generated the highest total product sales revenue?",
        "difficulty": "medium",
        "category": "ranking",
        "sql_features": ["SUM", "multi_join", "GROUP BY", "ORDER BY", "LIMIT"],
        "order_sensitive": True,
        "expected_sql": """
            SELECT cu.state,
                   SUM(oi.quantity * oi.unit_price) AS total_revenue
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.order_id
            JOIN customers cu ON o.customer_id = cu.customer_id
            GROUP BY cu.state
            ORDER BY total_revenue DESC
            LIMIT 3
        """,
    },
    {
        "id": 31,
        "question": "Which customers have placed more than 8 orders? Return customer_id, full name, and order count.",
        "difficulty": "hard",
        "category": "multi_step",
        "sql_features": ["JOIN", "GROUP BY", "HAVING", "COUNT", "ORDER BY"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT c.customer_id,
                   c.first_name || ' ' || c.last_name AS customer_name,
                   COUNT(DISTINCT o.order_id) AS order_count
            FROM customers c
            JOIN orders o ON c.customer_id = o.customer_id
            GROUP BY c.customer_id, c.first_name, c.last_name
            HAVING COUNT(DISTINCT o.order_id) > 8
            ORDER BY order_count DESC, c.customer_id ASC
        """,
    },
    {
        "id": 32,
        "question": "What percentage of ordered items were returned (return count divided by total order items times 100)?",
        "difficulty": "hard",
        "category": "business_analytics",
        "sql_features": ["COUNT", "subquery", "NULLIF", "percentage"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT (COUNT(DISTINCT r.return_id)::NUMERIC * 100.0 / NULLIF((SELECT COUNT(*) FROM order_items), 0)) AS return_rate_pct
            FROM returns r
        """,
    },
    {
        "id": 33,
        "question": "Rank the top 5 product categories by total units sold using DENSE_RANK.",
        "difficulty": "hard",
        "category": "ranking",
        "sql_features": ["DENSE_RANK", "SUM", "JOIN", "GROUP BY", "LIMIT"],
        "order_sensitive": True,
        "expected_sql": """
            SELECT c.category_name,
                   SUM(oi.quantity) AS units_sold,
                   DENSE_RANK() OVER (ORDER BY SUM(oi.quantity) DESC) AS sales_rank
            FROM order_items oi
            JOIN products p ON oi.product_id = p.product_id
            JOIN categories c ON p.category_id = c.category_id
            GROUP BY c.category_id, c.category_name
            ORDER BY sales_rank ASC
            LIMIT 5
        """,
    },
    {
        "id": 34,
        "question": "What is the average order value for each order status?",
        "difficulty": "hard",
        "category": "multi_step",
        "sql_features": ["CTE", "JOIN", "SUM", "AVG", "GROUP BY"],
        "order_sensitive": False,
        "expected_sql": """
            WITH order_totals AS (
                SELECT o.order_id,
                       o.status,
                       SUM(oi.quantity * oi.unit_price) AS order_total
                FROM orders o
                JOIN order_items oi ON o.order_id = oi.order_id
                GROUP BY o.order_id, o.status
            )
            SELECT status,
                   AVG(order_total) AS average_order_value
            FROM order_totals
            GROUP BY status
            ORDER BY average_order_value DESC
        """,
    },
    {
        "id": 35,
        "question": "Which 5 products have the highest profit per unit (price minus cost_price)?",
        "difficulty": "hard",
        "category": "business_analytics",
        "sql_features": ["arithmetic", "ORDER BY", "LIMIT"],
        "order_sensitive": True,
        "expected_sql": """
            SELECT product_name,
                   (price - cost_price) AS unit_profit
            FROM products
            ORDER BY unit_profit DESC
            LIMIT 5
        """,
    },
    {
        "id": 36,
        "question": "What is the total sales revenue by year for Delivered orders only, ordered chronologically?",
        "difficulty": "hard",
        "category": "date_filtering",
        "sql_features": ["EXTRACT", "SUM", "JOIN", "WHERE", "GROUP BY", "ORDER BY"],
        "order_sensitive": True,
        "expected_sql": """
            SELECT EXTRACT(YEAR FROM o.order_date)::INT AS order_year,
                   SUM(oi.quantity * oi.unit_price) AS delivered_revenue
            FROM orders o
            JOIN order_items oi ON o.order_id = oi.order_id
            WHERE o.status = 'Delivered'
            GROUP BY order_year
            ORDER BY order_year ASC
        """,
    },
    {
        "id": 37,
        "question": "How many products have never been ordered in any order item?",
        "difficulty": "hard",
        "category": "null_handling",
        "sql_features": ["LEFT JOIN", "IS NULL", "COUNT"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT COUNT(*) AS unordered_products
            FROM products p
            LEFT JOIN order_items oi ON p.product_id = oi.product_id
            WHERE oi.order_item_id IS NULL
        """,
    },
    {
        "id": 38,
        "question": "For each courier, what percentage of shipments have delivery_status equal to Delivered?",
        "difficulty": "hard",
        "category": "business_analytics",
        "sql_features": ["CASE", "SUM", "COUNT", "GROUP BY", "percentage"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT courier,
                   (SUM(CASE WHEN delivery_status = 'Delivered' THEN 1 ELSE 0 END)::NUMERIC * 100.0 / NULLIF(COUNT(*), 0)) AS delivered_pct
            FROM shipments
            GROUP BY courier
            ORDER BY delivered_pct DESC
        """,
    },
    {
        "id": 39,
        "question": "What is the average number of days between order_date and shipped_date for shipped orders?",
        "difficulty": "hard",
        "category": "date_filtering",
        "sql_features": ["AVG", "JOIN", "date_diff", "IS NOT NULL"],
        "order_sensitive": False,
        "expected_sql": """
            SELECT AVG(s.shipped_date - o.order_date::DATE) AS avg_days_to_ship
            FROM shipments s
            JOIN orders o ON s.order_id = o.order_id
            WHERE s.shipped_date IS NOT NULL
        """,
    },
    {
        "id": 40,
        "question": "Compare total gross revenue and total net revenue after subtracting discount_amount for each year ordered chronologically.",
        "difficulty": "hard",
        "category": "multi_step",
        "sql_features": ["EXTRACT", "SUM", "JOIN", "GROUP BY", "ORDER BY"],
        "order_sensitive": True,
        "expected_sql": """
            SELECT EXTRACT(YEAR FROM o.order_date)::INT AS order_year,
                   SUM(oi.quantity * oi.unit_price) AS gross_revenue,
                   SUM(oi.quantity * oi.unit_price - oi.discount_amount) AS net_revenue
            FROM orders o
            JOIN order_items oi ON o.order_id = oi.order_id
            GROUP BY order_year
            ORDER BY order_year ASC
        """,
    },
]
