from app.llm_client import generate_text, stream_text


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
    return generate_text(
        prompt,
        temperature=0.0,
        max_output_tokens=180,
    )


def generate_hybrid_answer_stream(question, data_result, document_answer):
    """Stream Gemini hybrid synthesis tokens live."""
    prompt = _build_hybrid_prompt(question, data_result, document_answer)
    yield from stream_text(
        prompt,
        temperature=0.0,
        max_output_tokens=180,
    )