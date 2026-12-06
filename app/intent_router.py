
import json
import re
import ollama


# =========================================================
# CONFIGURATION
# =========================================================

MODEL_NAME = "llama3.2:3b"

VALID_INTENTS = {
    "DATA",
    "DOCUMENT",
    "HYBRID",
    "AMBIGUOUS"
}


# =========================================================
# RULE-BASED KEYWORDS
# =========================================================

DATA_KEYWORDS = [
    "how many", "how much", "total", "average", "avg",
    "sum", "count", "maximum", "minimum", "highest",
    "lowest", "top", "most", "least", "sales",
    "revenue", "orders", "customers", "payments",
    "ratings", "rating", "quantity", "sold", "profit",
    "selling fastest", "best-performing", "best performing",
    "earnings", "break down", "breakdown", "compare",
    "purchases", "large purchases", "number of",
    "fastest selling", "fastest-selling",
    "best selling items", "best-selling items",
    "order value", "order count", "customer count",
    "total cost", "total amount", "how many times","percentage",
    "percentages",
    "deliveries",
    "late deliveries",
    "delivery delays",
    "delay rate",
    "delivery rate",
    "resolved"
    ]

DOCUMENT_KEYWORDS = [
    "policy", "policies", "rules", "terms",
    "return policy", "refund policy", "shipping policy",
    "payment policy", "seller policy", "discount policy",
    "what is the process", "how do i",
    "what are the rules", "eligible", "eligibility",
    "allowed", "not allowed", "refund", "refunds",
    "processed", "processing", "return window",
    "return eligibility", "eligible for returns",
    "return an item", "money back",
    "get their money back", "parcel", "delivery time",
    "delivery policy", "vendor obligations",
    "vendor have", "responsibilities", "obligations",
    "permitted", "cancel a payment", "return conditions",
    "under what circumstances", "return an order",
    "how can i return", "how to return",
    "delivery rules", "payment process","procedure",
    "procedures",
    "escalation procedure",
    "escalation process",
    "discount combinations",
    "discounts be combined",
    "combined discounts",
    "combine discounts","promotional discounts",
    "responding to complaints",
    "merchant follow",
    "steps must a merchant"
]


# =========================================================
# TEXT NORMALIZATION
# =========================================================

def normalize_question(question):
    question = question.lower().strip()
    question = re.sub(r"\s+", " ", question)
    return question


# =========================================================
# RULE-BASED CLASSIFIER
# =========================================================

def classify_with_rules(question):
    question = normalize_question(question)

    has_data = any(
        re.search(r"\b" + re.escape(keyword) + r"\b", question)
        for keyword in DATA_KEYWORDS
    )

    has_document = any(
        re.search(r"\b" + re.escape(keyword) + r"\b", question)
        for keyword in DOCUMENT_KEYWORDS
    )

    if has_data and has_document:
        return "HYBRID"

    if has_data:
        return "DATA"

    if has_document:
        return "DOCUMENT"

    return None

# =========================================================
# LLM CLASSIFIER
# =========================================================

def classify_with_llm(question):

    
    system_prompt = """
    You are an intent classification engine for an e-commerce AI Data Analyst.

    Classify each question into exactly ONE category.

    1. DATA:
    Questions requiring structured database queries.
    Examples:
    - How many orders were placed?
    - What is the total revenue?
    - Which products sold the most?
    - How many payments were completed?
    - What is the average order value?

    2. DOCUMENT:
    Questions about company policies, rules, procedures,
    eligibility, terms, or business processes.
    Examples:
    - What is the return policy?
    - Explain the procedure for cancelling a payment.
    - How can a customer get a refund?
    - What are the delivery rules?
    - Can a product be returned after 30 days?

    3. HYBRID:
    Questions that explicitly require BOTH database information
    AND company policy/document information.
    Examples:
    - How many orders were returned, and what is the return policy?
    - How many refunds were issued, and how are refunds processed?

    4. AMBIGUOUS:
    Questions unrelated to supported business data or company documents.
    Examples:
    - Tell me something interesting.
    - What should I do today?
    - Explain artificial intelligence.

    IMPORTANT CLASSIFICATION RULES:
    - A question about a payment procedure is DOCUMENT, not DATA.
    - A question about payment counts or payment amounts is DATA.
    - A question about orders alone is DATA.
    - A question about policies alone is DOCUMENT.
    - Do not classify something as HYBRID unless BOTH sources are needed.
    - Classify according to the information requested, not isolated keywords.

    Return ONLY valid JSON:
    {
        "intent": "DOCUMENT",
        "confidence": 0.95,
        "reason": "The question asks about a business procedure."
    }

    Confidence must be between 0 and 1.
    """


    try:

        response = ollama.chat(
            model=MODEL_NAME,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": question
                }
            ],
            options={
                "temperature": 0,
                "num_predict": 80,
            },
            keep_alive="10m",
            format="json"
        )

        raw_response = response["message"]["content"]

        result = json.loads(raw_response)

        intent = result.get("intent", "").upper()
        confidence = float(result.get("confidence", 0))
        reason = result.get("reason", "No reason provided.")

        if intent not in VALID_INTENTS:
            raise ValueError("Invalid intent returned by LLM.")

        if not 0 <= confidence <= 1:
            raise ValueError("Invalid confidence value.")

        return {
            "intent": intent,
            "confidence": confidence,
            "method": "LLM",
            "reason": reason
        }

    except Exception as error:

        return {
            "intent": "AMBIGUOUS",
            "confidence": 0.0,
            "method": "FALLBACK",
            "reason": f"LLM classification failed: {error}"
        }
def is_general_conversation(question):

    question = normalize_question(question)

    general_patterns = [
        r"what can you do\??",
        r"can you help me with something\??",
        r"what can you help me with\??",
       r"tell me about the latest developments[.!]?",
        r"latest developments\??"
    ]

    return any(
        re.fullmatch(pattern, question)
        for pattern in general_patterns
    )

# =========================================================
# UPLOADED DATASET SCHEMA MATCHING
# =========================================================

def _matches_uploaded_dataset(question, dataset=None, allowed_uploaded_tables=None):
    """
    Check if a question references an authorized uploaded table or its columns
    when rule-based business keywords did not match.
    """
    try:
        from app.schema_inspector import inspect_database
        schema = inspect_database()
    except Exception:
        return False

    q_lower = normalize_question(question)
    doc_word_set = set(DOCUMENT_KEYWORDS)
    allowed_set = set(allowed_uploaded_tables) if allowed_uploaded_tables is not None else None

    for table_name, info in schema.items():
        if not (table_name.startswith("uploaded_") or info.get("schema") == "uploaded"):
            continue
        if allowed_set is not None and table_name not in allowed_set:
            continue
        if dataset and dataset != "ecommerce" and table_name != dataset:
            continue

        display_name = re.sub(r"^uploaded_u_[0-9a-f]{8}_", "", table_name)
        if display_name == table_name and table_name.startswith("uploaded_"):
            display_name = table_name[len("uploaded_"):]
        table_words = [
            w for w in display_name.lower().replace("_", " ").split()
            if len(w) >= 3 and w not in doc_word_set
        ]

        for word in table_words:
            if re.search(r"\b" + re.escape(word) + r"\b", q_lower):
                return True

        for col in info.get("columns", []):
            col_name = col["name"].lower()
            readable_col = col_name.replace("_", " ")
            if len(col_name) >= 3 and col_name not in doc_word_set:
                if (
                    re.search(r"\b" + re.escape(col_name) + r"\b", q_lower)
                    or re.search(r"\b" + re.escape(readable_col) + r"\b", q_lower)
                ):
                    return True
                for part in readable_col.split():
                    if len(part) >= 4 and part not in doc_word_set:
                        if re.search(r"\b" + re.escape(part) + r"\b", q_lower):
                            return True

    return False


# =========================================================
# PUBLIC CLASSIFICATION FUNCTION
# =========================================================

def classify_intent_detailed(question, dataset=None, allowed_uploaded_tables=None):

    if not question or not question.strip():

        return {
            "intent": "AMBIGUOUS",
            "confidence": 1.0,
            "method": "VALIDATION",
            "reason": "The question is empty."
        }

    # Handle general conversational questions first
    if is_general_conversation(question):

        return {
            "intent": "AMBIGUOUS",
            "confidence": 0.95,
            "method": "RULE_BASED",
            "reason": "The question is general conversation, not a specific business data or document request."
        }

    rule_result = classify_with_rules(question)

    if rule_result is not None:

        return {
            "intent": rule_result,
            "confidence": 0.85,
            "method": "RULE_BASED",
            "reason": "Recognized business data or document keywords."
        }

    if dataset != "ecommerce" and _matches_uploaded_dataset(
        question,
        dataset=dataset,
        allowed_uploaded_tables=allowed_uploaded_tables,
    ):

        return {
            "intent": "DATA",
            "confidence": 0.85,
            "method": "UPLOADED_SCHEMA",
            "reason": "Question references an uploaded dataset table or column."
        }

    return classify_with_llm(question)
# =========================================================
# HUMAN-READABLE EXPLANATION
# =========================================================

def explain_intent(intent):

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

    return explanations.get(intent, "Unknown intent.")


# =========================================================
# INTERACTIVE TESTING
# =========================================================

if __name__ == "__main__":

    print("=" * 70)
    print("AI DATA ANALYST — HYBRID INTENT ROUTER")
    print("=" * 70)

    while True:

        question = input(
            "\nEnter your question (or type 'exit'): "
        )

        if question.lower().strip() == "exit":
            print("\nExiting...")
            break

        result = classify_intent_detailed(question)

        print("\n" + "-" * 70)
        print("INTENT:", result["intent"])
        print("CONFIDENCE:", result["confidence"])
        print("METHOD:", result["method"])
        print("REASON:", result["reason"])
        print("-" * 70)

        print(explain_intent(result["intent"]))
