from ollama import chat
from app.schema_retriever import (
    retrieve_relevant_tables,
    format_schema_for_llm
)


def generate_sql(question):
    """
    Generate a safe PostgreSQL SELECT query
    from a natural-language business question.
    """

    retrieved_schema = retrieve_relevant_tables(question)

    if not retrieved_schema:
        return None

    schema_text = format_schema_for_llm(
        retrieved_schema
    )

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

5. RETURNS:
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
        ]
    )

    sql = response["message"]["content"].strip()

    # Remove markdown code fences if generated
    if sql.startswith("```"):
        sql = sql.replace("```sql", "")
        sql = sql.replace("```", "")
        sql = sql.strip()

    return sql


def correct_sql(question, failed_sql, error_message):
    """
    Ask Llama to correct SQL after PostgreSQL
    returns an error.
    """

    retrieved_schema = retrieve_relevant_tables(question)

    if not retrieved_schema:
        return None

    schema_text = format_schema_for_llm(
        retrieved_schema
    )

    prompt = f"""
You are an expert PostgreSQL SQL debugger.

The following SQL query was generated for a user's question,
but PostgreSQL returned an error.

USER QUESTION:
{question}

DATABASE SCHEMA:
{schema_text}

FAILED SQL:
{failed_sql}

POSTGRESQL ERROR:
{error_message}

Generate a corrected PostgreSQL query.

RULES:

- Return ONLY ONE SELECT or WITH query.
- Use only tables and columns from the provided schema.
- Do not use INSERT, UPDATE, DELETE, DROP, ALTER,
  TRUNCATE, CREATE, GRANT, or REVOKE.
- Preserve the original user's intent.
- Do not invent columns or tables.
- Return ONLY SQL.
- Do not use markdown.
- Do not explain the correction.

CORRECTED SQL:
"""

    response = chat(
        model="llama3.2:3b",
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]
    )

    sql = response["message"]["content"].strip()

    # Remove markdown code fences if generated
    if sql.startswith("```"):
        sql = sql.replace("```sql", "")
        sql = sql.replace("```", "")
        sql = sql.strip()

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