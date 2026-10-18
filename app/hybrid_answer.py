from ollama import chat


def generate_hybrid_answer(question, data_result, document_answer):

    # Extract database information
    columns = data_result.get("columns", [])
    rows = data_result.get("rows", [])

    data_text = ""

    if rows:
        data_text = "\n".join(
            str(dict(zip(columns, row)))
            for row in rows
        )
    else:
        data_text = "No database results were found."

    prompt = f"""
You are an AI Data Analyst assistant.

Answer the user's HYBRID question by combining:
1. The database result.
2. The relevant company-document answer.

Do not invent information.

USER QUESTION:
{question}

DATABASE RESULT:
{data_text}

DOCUMENT ANSWER:
{document_answer}

Give one clear, concise answer that directly connects the database result
with the document information.

Do not mention internal processing, SQL, RAG, LLMs, or databases.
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

    return response["message"]["content"].strip()   