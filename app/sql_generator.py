
from ollama import chat
from app.schema_retriever import (
    retrieve_relevant_tables,
    format_schema_for_llm,
    is_uploaded_table
)
from app.sql_templates import try_generate_uploaded_sql_fast


def _uses_uploaded_dataset(retrieved_schema):
    if not retrieved_schema:
        return False
    first_table, first_info = next(iter(retrieved_schema.items()))
    return is_uploaded_table(first_table, first_info)


def _build_uploaded_sql_prompt(question, schema_text):
    return f"""
You are an expert PostgreSQL SQL generator.

Convert the user's natural-language question
into ONE correct PostgreSQL SELECT query
using ONLY the tables and columns in the provided schema.

DATABASE SCHEMA:
{schema_text}

SQL RULES:

- Generate ONLY ONE SELECT query.
- WITH queries are allowed.
- Never generate INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, GRANT, or REVOKE.
- Use ONLY tables and columns present in the provided DATABASE SCHEMA.
- Use the exact table and column names shown in the schema.
- Do NOT prefix column names with `uploaded.` (never write `uploaded.column_name`). Use plain column names or a short alias like `t.column_name`.
- Do not invent tables or columns.
- Do not assume e-commerce tables or formulas that are not in the schema.
- Whenever a question asks for a breakdown by a dimension or asks "which <group> has/generated the highest/lowest/most ...",
  include that grouping column in BOTH SELECT and GROUP BY.
- For "which <group> has/generated the highest/most ..." questions, ALWAYS include `ORDER BY <metric> DESC LIMIT 1`.
- For "top N" questions, ALWAYS include `ORDER BY <metric> DESC LIMIT N`.
- For "lowest" or "bottom N" questions, ALWAYS include `ORDER BY <metric> ASC LIMIT N`.
- Ignore NULL values naturally with SQL aggregates (AVG, SUM, MIN, MAX, COUNT(col)).
- Use clear aliases for aggregate outputs (e.g. AS average_salary).
- Return ONLY the SQL query.
- Do not return markdown code fences, explanations, or text before/after the SQL.
- The output must begin directly with SELECT or WITH.

EXAMPLE PATTERN FOR "Which <group> has the highest/most ...":
SELECT group_col, AVG(metric_col) AS average_metric
FROM uploaded_dataset
GROUP BY group_col
ORDER BY average_metric DESC
LIMIT 1;

USER QUESTION:
{question}

SQL:
"""


def _build_uploaded_correction_prompt(question, schema_text, failed_sql, error_message):
    return f"""
You are an expert PostgreSQL SQL debugger.

Your task is to FIX the failed SQL query using ONLY the provided schema.

USER QUESTION:
{question}

DATABASE SCHEMA:
{schema_text}

FAILED SQL:
{failed_sql}

POSTGRESQL ERROR:
{error_message}

RULES:

- Return exactly one complete PostgreSQL SELECT query.
- Use ONLY tables and columns present in the DATABASE SCHEMA.
- Do NOT prefix column names with `uploaded.` (never write `uploaded.column_name`). Use plain column names or a short alias like `t.column_name`.
- Do not use INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, GRANT, or REVOKE.
- Do not invent tables or columns.
- Preserve all requested output columns, aggregations, filters, grouping, sorting, and LIMIT clauses.
- Return ONLY SQL with no markdown or explanations.
- The output must begin directly with SELECT or WITH.

CORRECTED SQL:
"""


def generate_sql(question, dataset=None, retrieved_schema=None):
    """
    Generate a safe PostgreSQL SELECT query
    from a natural-language business question.
    """

    if retrieved_schema is None:
        retrieved_schema = retrieve_relevant_tables(question, dataset=dataset)

    if not retrieved_schema:
        return None

    schema_text = format_schema_for_llm(
        retrieved_schema
    )

    if _uses_uploaded_dataset(retrieved_schema):
        fast_sql = try_generate_uploaded_sql_fast(question, retrieved_schema)
        if fast_sql:
            return fast_sql
        prompt = _build_uploaded_sql_prompt(question, schema_text)
        response = chat(
            model="llama3.2:3b",
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0, "num_predict": 200},
            keep_alive="10m",
        )
        sql = response["message"]["content"].strip()
        if sql.startswith("```"):
            sql = sql.replace("```sql", "").replace("```", "").strip()
        return sql

    prompt = f"""
You are an expert PostgreSQL SQL generator
for an e-commerce analytics system.

Convert the user's natural-language question
into ONE correct PostgreSQL SELECT query.

DATABASE SCHEMA:
{schema_text}

IMPORTANT BUSINESS DEFINITIONS:

1. SALES VALUE / SALES:
   Sales means the monetary value of products sold.

   Calculate sales as:
   SUM(order_items.quantity * order_items.unit_price)

2. UNITS SOLD:
   If the user specifically asks for units sold,
   calculate:
   SUM(order_items.quantity)

3. NUMBER OF ORDERS:
   Count unique orders using:
   COUNT(DISTINCT orders.order_id)

4. NUMBER OF CUSTOMERS:
   Count unique customers using:
   COUNT(DISTINCT customers.customer_id)
   
5. PAYMENT STATUS AND REFUNDS:

   - For questions about refunded payments, use
     the payments table.
   - Identify refunded payments using:
     payments.payment_status = 'refunded'
   - Count matching payment records using COUNT(*).
   - Never use the returns table to count refunded payments.
   - Do not add extra columns or explanatory text to SQL.

6. RETURNS:
   Use the returns table when the question is
   about returned products or return counts.

   If the user asks which product has the highest
   number of returns, calculate:
   COUNT(returns.return_id)

   Join returns to products using:
   returns.product_id = products.product_id

   Return only:
   - product name
   - return count

   GROUP BY both the product ID and product name.

   Example pattern:

   SELECT
       p.product_name,
       COUNT(r.return_id) AS return_count
   FROM returns r
   JOIN products p
       ON r.product_id = p.product_id
   GROUP BY p.product_id, p.product_name
   ORDER BY return_count DESC
   LIMIT 1;

6. REVENUE:
   For this project, revenue from product sales means:
   SUM(order_items.quantity * order_items.unit_price)


QUESTION INTERPRETATION AND AGGREGATION RULES:

1. GROUP BY QUESTIONS:
   If the user asks for a breakdown BY a particular
   dimension, include that dimension in SELECT and GROUP BY.

   Examples:
   - Orders by status: SELECT status, COUNT(*)
   - Customers by state: SELECT state, COUNT(DISTINCT customer_id)
   - Payments by status: SELECT payment_status, COUNT(*)
   - Revenue by category: SELECT category_name, SUM(...)

2. AVERAGE ORDER VALUE:
   AVERAGE ORDER VALUE means:
   First calculate the total sales value of each order.
   Then calculate the average of those order totals.

   Use this pattern:

   SELECT AVG(order_total) AS average_order_value
   FROM (
       SELECT order_id,
              SUM(quantity * unit_price) AS order_total
       FROM order_items
       GROUP BY order_id
   ) AS order_totals;

   NEVER calculate average order value using:
   AVG(quantity * unit_price).

3. COMPLETE RESULTS:
   - If the user asks for a breakdown by category,
     status, state, reason, or payment status,
     return all matching groups.
   - Do not add LIMIT unless the user explicitly
     requests a specific number of results.
   - Never use LIMIT 1 simply because the question
     asks for a single metric per group.

4. OUTPUT COLUMNS:
   - Include the grouping column in SELECT.
   - Include the requested aggregate or metric.
   - Do not return only a count when the user asks
     for a breakdown by a dimension.
   - Preserve the meaning of the original question.

5. SORTING:
   - For top-N questions, sort by the requested metric
     in descending order.
   - For breakdown questions, sorting is optional
     unless requested, but all groups must be returned.

6. CUSTOMER COUNTS:
   When asked for customers by state, count customer IDs
   separately within each state.
   Do not count the number of distinct states.


EXACT QUERY PATTERNS:

1. OVERALL REVENUE:
   When asked for total or overall revenue,
   return exactly ONE aggregate result.

   SELECT SUM(quantity * unit_price) AS total_revenue
   FROM order_items;

   Do not JOIN products or GROUP BY product
   unless the question asks for a product breakdown.

2. AVERAGE ORDER VALUE:
   Use this exact structure:

   SELECT AVG(order_total) AS average_order_value
   FROM (
       SELECT order_id,
              SUM(quantity * unit_price) AS order_total
       FROM order_items
       GROUP BY order_id
   ) AS order_totals;

   IMPORTANT:
   The outer query must reference order_total directly.
   Do not use oi.order_total or any other undefined alias.

3. REFUND AMOUNT BY REASON:

   SELECT reason,
          SUM(refund_amount) AS total_refund
   FROM returns
   GROUP BY reason;

4. CUSTOMERS BY STATE:

   SELECT state,
          COUNT(DISTINCT customer_id) AS customer_count
   FROM customers
   GROUP BY state;

5. PAYMENTS BY STATUS:

   SELECT payment_status,
          COUNT(*) AS payment_count
   FROM payments
   GROUP BY payment_status;


SQL RULES:

- Generate ONLY ONE SELECT query.
- WITH queries are allowed.
- Never generate INSERT.
- Never generate UPDATE.
- Never generate DELETE.
- Never generate DROP.
- Never generate ALTER.
- Never generate TRUNCATE.
- Never generate CREATE.
- Never generate GRANT.
- Never generate REVOKE.
- Use ONLY tables and columns present in the provided schema.
- Use proper foreign-key relationships for JOINs.

For revenue calculations by product category, always use:
SUM(order_items.quantity * order_items.unit_price).

Do not use products.price for revenue calculations.

IMPORTANT GROUPING AND JOIN RULES:

1. Whenever a question asks for a breakdown by a dimension,
   ALWAYS include that dimension in the SELECT clause
   as well as the GROUP BY clause.

2. Example:
   For orders grouped by status, SELECT must include
   orders.status along with COUNT(order_id).

3. The products table does NOT contain category_name.
   To retrieve category names:
   JOIN products p ON oi.product_id = p.product_id
   JOIN categories c ON p.category_id = c.category_id

4. For revenue by product category:
   SELECT c.category_name,
          SUM(oi.quantity * oi.unit_price)
   GROUP BY c.category_id, c.category_name.

5. Never reference a column from a table that does not
   contain that column. Follow the retrieved database schema.

- orders.order_id = order_items.order_id
- order_items.product_id = products.product_id


For product sales or revenue queries:
- Join order_items to products using:
  oi.product_id = p.product_id
- NEVER join orders directly to products using:
  o.order_id = p.product_id
- Calculate product revenue using:
  SUM(oi.quantity * oi.unit_price)
- Group product results by p.product_id and p.product_name.

Example of a correct product revenue query:

SELECT
    p.product_name,
    SUM(oi.quantity * oi.unit_price) AS revenue
FROM order_items oi
JOIN products p
    ON oi.product_id = p.product_id
GROUP BY p.product_id, p.product_name
ORDER BY revenue DESC
LIMIT 5;

- Do not invent columns.
- Do not invent tables.
- Use clear table aliases such as:
  p for products
  oi for order_items
  o for orders
  c for customers
  r for returns
- When using aggregate functions, use meaningful aliases.
- When selecting a product name and aggregating sales,
  GROUP BY the product ID and product name.
- For top-N questions, use ORDER BY and LIMIT.
- Select only the columns and metrics necessary to answer
  the user's question.
- Never include extra metrics that the user did not ask for.
- If the user asks for products by sales, return only product name and sales.
- Do not add ranking functions such as RANK(), DENSE_RANK(),
  ROW_NUMBER(), or extra metrics unless the user explicitly
  asks for ranking information.
- Return ONLY SQL.
- Do not return markdown.
- Do not explain the SQL.

STRICT OUTPUT FORMAT:

Return ONLY the SQL query.

Never include:
- Explanations
- Introductory sentences
- Markdown code fences
- Text before or after the SQL query

The output must begin directly with SELECT or WITH.

For average order value:
Calculate the total sales value for each individual order
using SUM(quantity * unit_price), grouped by order_id.
Then calculate AVG(order_total) from those order totals.

Never replace an average calculation with SUM().
Never change the business meaning of the user's question
when correcting SQL.

USER QUESTION:
{question}

SQL:
"""

    response = chat(
        model="llama3.2:3b",
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ],
        options={
            "temperature": 0,
            "num_predict": 220,
        },
        keep_alive="10m",
    )

    sql = response["message"]["content"].strip()

    # Remove markdown code fences if generated
    if sql.startswith("```"):
        sql = sql.replace("```sql", "")
        sql = sql.replace("```", "")
        sql = sql.strip()

    return sql


def correct_sql(question, failed_sql, error_message, dataset=None, retrieved_schema=None):
    """
    Correct SQL using the original question,
    database schema, and PostgreSQL error.
    """

    if retrieved_schema is None:
        retrieved_schema = retrieve_relevant_tables(question, dataset=dataset)

    if not retrieved_schema:
        return None

    schema_text = format_schema_for_llm(
        retrieved_schema
    )

    if _uses_uploaded_dataset(retrieved_schema):
        prompt = _build_uploaded_correction_prompt(
            question,
            schema_text,
            failed_sql,
            error_message,
        )
    else:
        prompt = f"""
You are an expert PostgreSQL SQL debugger.

Your task is to FIX the failed SQL query.

USER QUESTION:
{question}

DATABASE SCHEMA:
{schema_text}

FAILED SQL:
{failed_sql}

POSTGRESQL ERROR:
{error_message}

IMPORTANT DEBUGGING INSTRUCTIONS:

1. Identify the exact cause of the PostgreSQL error.
2. Carefully inspect the provided database schema.
3. Pay special attention to PRIMARY KEY and FOREIGN KEY relationships.
4. Never assume a column belongs to a table.
5. Verify that every JOIN uses columns that actually exist.
6. Follow PostgreSQL HINT messages when they identify
   the correct table or column.
7. If a column is missing from one table, check whether
   the same column exists in another referenced table.
8. Use the correct foreign-key relationship from the schema.
9. Do not retain an incorrect JOIN condition from the failed SQL.
10. Preserve all requested output columns, aggregations,
    filters, grouping, sorting, and LIMIT clauses.
11. Do not remove requested columns or change the user's intent
    just to avoid the error.
12. Return a complete executable query.

13. If the user asks for average order value (AOV),
    preserve the original business meaning.

    Calculate each order's total using:
    SUM(quantity * unit_price)
    grouped by order_id.

    Then calculate:
    AVG(order_total)

    Use a subquery to calculate individual order totals.

    NEVER replace AVG(order_total) with SUM().
    NEVER use AVG(quantity * unit_price).
    NEVER simplify AOV into total revenue.

EXAMPLE:

Incorrect:
SELECT SUM(oi.quantity * oi.unit_price) AS total_sales_revenue

Correct:
SELECT SUM(oi.quantity * oi.unit_price) AS total_sales_revenue
FROM order_items oi;

RULES:

- Return exactly one complete PostgreSQL SELECT query.
- WITH queries are allowed only when necessary.
- Do not use INSERT, UPDATE, DELETE, DROP, ALTER,
  TRUNCATE, CREATE, GRANT, or REVOKE.
- Do not invent tables or columns.
- Return ONLY SQL.
- Do not use markdown or explanations.
- Do not remove required SELECT columns or GROUP BY logic
  when correcting a JOIN error.

CORRECTED SQL:
"""

    response = chat(
        model="llama3.2:3b",
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ],
        options={
            "temperature": 0,
            "num_predict": 220,
        },
        keep_alive="10m",
    )

    sql = response["message"]["content"].strip()

    if sql.startswith("```"):
        sql = sql.replace("```sql", "")
        sql = sql.replace("```", "").strip()

    return sql


if __name__ == "__main__":

    question = input(
        "\nEnter your data question: "
    )

    sql = generate_sql(question)

    print("\n" + "=" * 70)
    print("GENERATED SQL")
    print("=" * 70)

    if sql:
        print(sql)
    else:
        print("Could not generate SQL.")
