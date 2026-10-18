import re


FORBIDDEN_KEYWORDS = [
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "TRUNCATE",
    "CREATE",
    "GRANT",
    "REVOKE"
]


def validate_sql(sql):
    """
    Validate SQL before it is sent to PostgreSQL.
    """

    if not sql:
        return False, "SQL query is empty."

    # Remove leading/trailing whitespace
    sql = sql.strip()

    # Remove trailing semicolon for checking
    cleaned_sql = sql.rstrip(";").strip()

    # Must start with SELECT or WITH
    if not re.match(r"^(SELECT|WITH)\b", cleaned_sql, re.IGNORECASE):
        return False, "Only SELECT or WITH queries are allowed."

    # Check for forbidden operations
    for keyword in FORBIDDEN_KEYWORDS:

        pattern = rf"\b{keyword}\b"

        if re.search(
            pattern,
            cleaned_sql,
            re.IGNORECASE
        ):
            return False, f"Forbidden SQL operation detected: {keyword}"

    # Prevent multiple statements
    if ";" in cleaned_sql:
        return False, "Multiple SQL statements are not allowed."

    return True, "SQL is valid."


if __name__ == "__main__":

    test_queries = [

        "SELECT * FROM products",

        "SELECT product_name FROM products LIMIT 5",

        "DELETE FROM products",

        "DROP TABLE products",

        "UPDATE products SET price = 100",

        "INSERT INTO products VALUES (1, 'Test')"

    ]

    print("\nSQL VALIDATOR TEST")
    print("=" * 60)

    for query in test_queries:

        valid, message = validate_sql(query)

        print("\nSQL:")
        print(query)

        print("Result:", valid)
        print("Message:", message)