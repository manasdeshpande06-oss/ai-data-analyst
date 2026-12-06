from ollama import chat


def _build_hybrid_prompt(question, data_result, document_answer):
    columns = data_result.get("columns", [])
    rows = data_result.get("rows", [])

    if rows:
        data_text = "\n".join(
            str(dict(zip(columns, row)))
            for row in rows
        )
    else:
        data_text = "No database results were found."

    return f"""You are an AI Data Analyst assistant.

Combine the verified database result and the company policy answer without inventing facts.
- Describe database results accurately; if payments with payment_status = 'refunded' returns 0, do not claim no refunds were ever processed, and do not confuse returns with payment refunds.
- Distinguish database findings from policy rules concisely, without mentioning SQL, RAG, LLMs, or databases.

QUESTION: {question}
DATABASE RESULT: {data_text}
POLICY ANSWER: {document_answer}

ANSWER:"""


def generate_hybrid_answer(question, data_result, document_answer):
    prompt = _build_hybrid_prompt(question, data_result, document_answer)
    response = chat(
        model="llama3.2:3b",
        messages=[{"role": "user", "content": prompt}],
        options={"temperature": 0, "num_predict": 180},
        keep_alive="10m",
    )
    return response["message"]["content"].strip()


def generate_hybrid_answer_stream(question, data_result, document_answer):
    """Stream Ollama hybrid synthesis tokens live."""
    prompt = _build_hybrid_prompt(question, data_result, document_answer)
    stream = chat(
        model="llama3.2:3b",
        messages=[{"role": "user", "content": prompt}],
        options={"temperature": 0, "num_predict": 180},
        keep_alive="10m",
        stream=True,
    )
    for chunk in stream:
        token = (chunk.get("message") or {}).get("content") or ""
        if token:
            yield token