from app.schema_inspector import inspect_database


TABLE_KEYWORDS = {
    "customers": [
        "customer", "customers", "buyer", "buyers", "user", "users"
    ],
    "sellers": [
        "seller", "sellers", "vendor", "vendors", "merchant", "merchants"
    ],
    "categories": [
        "category", "categories", "type", "department"
    ],
    "products": [
        "product", "products", "item", "items", "goods"
    ],
    "discounts": [
        "discount", "discounts", "offer", "offers", "coupon", "coupons"
    ],
    "orders": [
        "order", "orders", "purchase", "purchases", "transaction"
    ],
    "order_items": [
        "order item", "order items", "quantity", "units", "sold", "sales"
    ],
    "payments": [
        "payment", "payments", "paid", "revenue", "amount paid"
    ],
    "shipments": [
        "shipment", "shipments", "shipping", "delivery", "delivered"
    ],
    "returns": [
        "return", "returns", "refund", "refunds", "returned"
    ],
    "reviews": [
        "review", "reviews", "rating", "ratings", "feedback"
    ]
}


def calculate_relevance(question, table_name, schema):

    question = question.lower()
    score = 0

    # Match table name
    table_words = table_name.lower().replace("_", " ").split()

    for word in table_words:
        if word in question:
            score += 3

    # Match keywords
    for keyword in TABLE_KEYWORDS.get(table_name, []):

        if keyword in question:
            score += 2

    # Match column names
    for column in schema[table_name]["columns"]:

        column_name = column["name"].lower()
        readable_name = column_name.replace("_", " ")

        if column_name in question:
            score += 1

        if readable_name in question:
            score += 1

    return score


def get_related_tables(table_name, schema):

    """
    Find tables directly connected through
    foreign-key relationships.
    """

    related = set()

    # Tables referenced by this table
    for fk in schema[table_name]["foreign_keys"]:

        related.add(
            fk["references_table"]
        )

    # Tables that reference this table
    for other_table, info in schema.items():

        for fk in info["foreign_keys"]:

            if fk["references_table"] == table_name:

                related.add(other_table)

    return related


def retrieve_relevant_tables(question, top_k=3):

    schema = inspect_database()

    scores = []

    # Calculate relevance for every table
    for table_name in schema:

        score = calculate_relevance(
            question,
            table_name,
            schema
        )

        scores.append(
            (table_name, score)
        )

    # Highest score first
    scores.sort(
        key=lambda x: x[1],
        reverse=True
    )

    # Select strongest matches
    selected_tables = [
        table
        for table, score in scores
        if score > 0
    ][:top_k]

    # Add related tables only when
    # they also have some relevance
    for table in list(selected_tables):

        related_tables = get_related_tables(
            table,
            schema
        )

        for related in related_tables:

            related_score = calculate_relevance(
                question,
                related,
                schema
            )

            if related_score > 0:
                selected_tables.append(
                    related
                )

    # Remove duplicates
    selected_tables = list(
        dict.fromkeys(selected_tables)
    )

    return {
        table: schema[table]
        for table in selected_tables
    }


def format_schema_for_llm(schema):

    output = []

    for table_name, info in schema.items():

        output.append(
            f"TABLE: {table_name}"
        )

        output.append("COLUMNS:")

        for column in info["columns"]:

            output.append(
                f"- {column['name']} ({column['type']})"
            )

        if info["primary_keys"]:

            output.append(
                "PRIMARY KEY: "
                + ", ".join(info["primary_keys"])
            )

        if info["foreign_keys"]:

            output.append("FOREIGN KEYS:")

            for fk in info["foreign_keys"]:

                output.append(
                    f"- {fk['column']} → "
                    f"{fk['references_table']}."
                    f"{fk['references_column']}"
                )

        output.append("")

    return "\n".join(output)


if __name__ == "__main__":

    question = input(
        "\nEnter your question: "
    )

    retrieved_schema = retrieve_relevant_tables(
        question
    )

    print("\n" + "=" * 70)
    print("RELEVANT TABLES")
    print("=" * 70)

    if not retrieved_schema:

        print("No relevant tables found.")

    else:

        for table in retrieved_schema:

            print(f"\n✓ {table}")

    print("\n" + "=" * 70)
    print("SCHEMA FOR LLM")
    print("=" * 70)

    print(
        format_schema_for_llm(
            retrieved_schema
        )
    )