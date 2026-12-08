from app.llm_client import generate_json


def decompose_hybrid_question(question):

    prompt = f"""
You are a question decomposition system for an AI Data Analyst.

The user has asked a HYBRID question containing:
1. A question that should be answered using business database data.
2. A question that should be answered using company documents or policies.

Split the question into exactly two sub-questions.

Return ONLY valid JSON in this exact format:

{{
    "data_question": "database question",
    "document_question": "document question"
}}

Rules:
- data_question must ask only for information obtainable from the database.
- document_question must ask only for information obtainable from company documents or policies.
- Do not answer the questions.
- Do not add explanations.
- Do not use markdown.
- Preserve important business terms from the original question.
- Make both sub-questions completely self-contained.
- Never use vague references such as "those refunds",
  "these payments", "that policy", or "the above".
- Replace vague references with the exact business subject.
- For refund questions, distinguish payment refunds from product returns.
- Keep the document question focused on what the policies actually explain.
- Never introduce dates, time periods, filters, or conditions
  that the user did not specify.
- Preserve the exact time scope of the original question.
- If no date range is mentioned, do not add any date restriction.
- Do not change the meaning of the original question.

USER QUESTION:
{question} 
"""

    result = generate_json(
        prompt,
        temperature=0.0,
        max_output_tokens=140,
    )

    data_q = result.get("data_question")
    doc_q = result.get("document_question")

    if not isinstance(data_q, str) or not data_q.strip():
        return {
            "error": "Decomposer response is missing data_question.",
            "raw_response": result,
        }

    if not isinstance(doc_q, str) or not doc_q.strip():
        return {
            "error": "Decomposer response is missing document_question.",
            "raw_response": result,
        }

    return {
        "data_question": data_q.strip(),
        "document_question": doc_q.strip(),
    }


if __name__ == "__main__":

    question = input("\nEnter a hybrid question: ")

    result = decompose_hybrid_question(question)

    print("\n" + "=" * 70)
    print("HYBRID QUESTION DECOMPOSITION")
    print("=" * 70)

    print("\nRAW RESULT:")
    print(result)

    if "error" in result:
        print("\nDecomposition failed.")
    else:
        print("\nData Question:")
        print(result["data_question"])

        print("\nDocument Question:")
        print(result["document_question"])