
from app.llm_client import generate_text, strip_markdown_fences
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
- Use ONLY the exact table name and columns shown in DATABASE SCHEMA (e.g. FROM uploaded.<table_name>).
- Always include a FROM clause matching the exact schema table name.
- Never reference undeclared table aliases (such as s.col or o.col) unless you explicitly declare that alias in FROM (e.g. FROM uploaded.table_name AS t). Do NOT prefix column names with `uploaded.` (never write `uploaded.column_name`).
- Do not invent tables, columns, or e-commerce formulas not in DATABASE SCHEMA.
- Respect column data types shown in DATABASE SCHEMA:
  * On native `date` or `timestamp` columns, use PostgreSQL date functions directly: EXTRACT(YEAR FROM col), EXTRACT(QUARTER FROM col), DATE_TRUNC('month', col), TO_CHAR(DATE_TRUNC('month', col), 'YYYY-MM'), and standard date comparisons like col >= DATE '2017-01-01' AND col <= DATE '2017-12-31' (or BETWEEN '2017-01-01' AND '2017-12-31').
  * NEVER cast `date` or `timestamp` columns to NUMERIC (`::numeric`, CAST(... AS numeric)).
  * NEVER use SUBSTR(), SUBSTRING(), or LEFT() on native `date` or `timestamp` columns.
  * On `text` columns containing date strings, do NOT pass them directly to DATE_TRUNC() or EXTRACT() without parsing with an explicit known format via TO_DATE(col, '<fmt>'), and never cast them to NUMERIC.
  * Do not assume a column is DATE just because its name includes "date" — verify its `(type)` in DATABASE SCHEMA.
- BREAKDOWN & GROUPING RULES (COMPLETE RESULTS):
  * For breakdowns by a dimension or time period ("by segment", "by category", "across all regions", "monthly", "quarterly", "yearly"), include the grouping column/expression in BOTH SELECT and GROUP BY and return ALL matching groups. NEVER add LIMIT 1 to a multi-group breakdown!
  * Only use `ORDER BY <metric> DESC LIMIT 1` when the user explicitly asks for the single winner ("Which <group> has the highest/most..."), or `LIMIT N` when asked for Top N / Bottom N.
- KPI FORMULAS WHEN RELEVANT COLUMNS EXIST:
  * Average Order Value (AOV): When order_id exists, FIRST compute order totals in a subquery/CTE grouped by order_id (SUM(sales_col)), THEN compute AVG(order_total). Never cast order_date or order_id to numeric.
  * Profit Margin: When asked for profit margin with profit and sales columns, compute SUM(profit) / NULLIF(SUM(sales), 0) (multiply by 100.0 if percentage is requested).
- Ignore NULL values naturally with SQL aggregates (AVG, SUM, MIN, MAX, COUNT(col)).
- Use clear aliases for outputs.
- Return ONLY the SQL query without markdown fences or explanations. Must begin directly with SELECT or WITH.

EXAMPLE 1 — Multi-group breakdown (returns all groups, NO LIMIT):
SELECT category, SUM(sales) AS total_sales
FROM uploaded.example_table
GROUP BY category
ORDER BY total_sales DESC;

EXAMPLE 2 — Single highest winner (LIMIT 1):
SELECT group_col, AVG(metric_col) AS average_metric
FROM uploaded.example_table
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
- Use ONLY the exact table and columns present in DATABASE SCHEMA, always including a valid FROM clause.
- If the error mentions an undefined alias or missing FROM-clause entry (e.g. "s" or "o"), remove the undeclared alias or declare a valid alias in FROM (e.g. FROM uploaded.table_name AS t). Never prefix columns with `uploaded.`.
- If the error involves casting dates to numeric, SUBSTR on a date, or date_trunc on text:
  * On native `date`/`timestamp` columns, use EXTRACT(YEAR/QUARTER FROM col) or DATE_TRUNC('month', col) directly without ::numeric or SUBSTR.
  * Never repeat invalid casts such as order_date::numeric or CAST(order_date AS numeric).
- Preserve all requested output columns, aggregations, filters, grouping (no spurious LIMIT 1 on breakdowns), sorting, and LIMIT clauses.
- Do not use INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, GRANT, or REVOKE.
- Return ONLY SQL with no markdown or explanations, starting directly with SELECT or WITH.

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
        sql = strip_markdown_fences(
            generate_text(prompt, temperature=0.0, max_output_tokens=450)
        )
        return sql or None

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
- For DATE or TIMESTAMP columns, use EXTRACT(YEAR/QUARTER FROM col) or DATE_TRUNC('month', col) directly; NEVER cast dates to numeric or call SUBSTR() on date columns.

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

    sql = strip_markdown_fences(
        generate_text(prompt, temperature=0.0, max_output_tokens=450)
    )
    return sql or None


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

    sql = strip_markdown_fences(
        generate_text(prompt, temperature=0.0, max_output_tokens=450)
    )
    return sql or None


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
