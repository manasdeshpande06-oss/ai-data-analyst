
# pyrefly: ignore [missing-import]
from ollama import chat
from app.vector_store import search_documents

def generate_answer(question, top_k=3):
    # Retrieve relevant document chunks
    results = search_documents(question, top_k=top_k)

    if not results:
        return "I could not find relevant information in the documents."

    # Build context
    context = "\n\n".join(
        [
            f"Source: {result['filename']}\n"
            f"Content: {result['text']}"
            for result in results
        ]
    )

    prompt = f"""
You are an AI Data Analyst assistant.

Answer the user's question using ONLY the provided document context.

If the context does not contain enough information, say:
"I don't have enough information in the provided documents."

Do not invent facts.

DOCUMENT CONTEXT:
{context}

USER QUESTION:
{question}

Give a clear and concise answer.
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

    return response["message"]["content"]


if __name__ == "__main__":
    question = input("Ask a question: ")

    answer = generate_answer(question)

    print("\nAnswer:")
    print(answer)