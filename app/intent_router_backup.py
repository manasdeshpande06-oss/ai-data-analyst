def classify_intent(question):
    """
    Classify a user question into:
    DATA, DOCUMENT, HYBRID, or AMBIGUOUS
    """

    question = question.lower().strip()

    # Words commonly associated with database/data questions
   # pyrefly: ignore[parse-error]
    data_keywords = [
        "how many",
        "how much",
        "total",
        "average",
        "avg",
        "sum",
        "count",
        "maximum",
        "minimum",
        "highest",
        "lowest",
        "top",
        "most",
        "least",
        "sales",
        "revenue",
        "orders",
        "customers",
        "payments",
        "ratings",
        "rating",
        "quantity",
        "sold",
        "profit",
        "selling fastest",
        "best-performing",
        "best performing",
        "earnings",
        "break down",
        "breakdown",
        "compare",
        "purchases",
        "large purchases",
        "number of",
        "selling fastest",
        "fastest selling",
        "fastest-selling",
        "best selling items",
        "best-selling items"
]

    document_keywords = [
        "policy",
        "policies",
        "rules",
        "terms",
        "return policy",
        "refund policy",
        "shipping policy",
        "payment policy",
        "seller policy",
        "discount policy",
        "what is the process",
        "how do i",
        "what are the rules",
        "eligible",
        "eligibility",
        "allowed",
        "not allowed",
        "refund",
        "refunds",
        "processed",
        "processing",
        "return window",
        "return eligibility",
        "eligible for returns",
        "return an item",
        "return an item",
        "money back",
        "get their money back",
        "parcel",
        "delivery time",
        "delivery policy",
        "vendor obligations",
        "vendor have",
        "responsibilities",
        "obligations",
        "permitted",
        "cancel a payment",
        "return conditions",
        "under what circumstances"
]
    # pyrefly: ignore[parse-error]
    has_data = any(
        keyword in question
        for keyword in data_keywords
    )

    has_document = any(
        keyword in question
        for keyword in document_keywords
    )

    # Hybrid question
    if has_data and has_document:
        return "HYBRID"

    # Document question
    if has_document:
        return "DOCUMENT"

    # Data question
    if has_data:
        return "DATA"

    # Unable to confidently classify
    return "AMBIGUOUS"


def explain_intent(intent):
    """
    Provide a human-readable explanation
    for the selected intent.
    """

    explanations = {

        "DATA":
            "This question requires querying structured database data.",

        "DOCUMENT":
            "This question requires retrieving information from documents.",

        "HYBRID":
            "This question requires both database data and document information.",

        "AMBIGUOUS":
            "The system cannot confidently determine whether this is a data or document question."
    }

    return explanations[intent]


if __name__ == "__main__":

    print("=" * 70)
    print("AI DATA ANALYST — INTENT ROUTER")
    print("=" * 70)

    while True:

        question = input(
            "\nEnter your question (or type 'exit'): "
        )

        if question.lower().strip() == "exit":
            print("\nExiting...")
            break

        intent = classify_intent(question)

        print("\n" + "-" * 70)
        print(f"INTENT: {intent}")
        print("-" * 70)

        print(
            explain_intent(intent)
        # pyrefly: ignore[parse-error]
        )