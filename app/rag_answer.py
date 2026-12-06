
# pyrefly: ignore [missing-import]

from ollama import chat
from collections import defaultdict

from app.vector_store import search_documents


RELEVANCE_THRESHOLD = 0.30
TOP_K = 6
MAX_DOCUMENTS = 2

# Minimum difference between the best document's score
# and another document's score for it to be selected.
DOCUMENT_SCORE_MARGIN = 0.08


def generate_answer(question, top_k=TOP_K):

    # --------------------------------------------------
    # Retrieve candidate document chunks
    # --------------------------------------------------

    results = search_documents(
        question,
        top_k=top_k
    )

    # Filter chunks using similarity threshold
    relevant_results = [
        result
        for result in results
        if result["score"] >= RELEVANCE_THRESHOLD
    ]

    if not relevant_results:
        return "I don't have enough information in the provided documents."

    # --------------------------------------------------
    # Group chunks by document filename
    # --------------------------------------------------

    grouped_documents = defaultdict(list)

    for result in relevant_results:
        grouped_documents[result["filename"]].append(result)

    # --------------------------------------------------
    # Calculate document-level relevance scores
    # --------------------------------------------------

    document_scores = []

    for filename, chunks in grouped_documents.items():

        scores = [
            chunk["score"]
            for chunk in chunks
        ]

        highest_score = max(scores)
        average_score = sum(scores) / len(scores)

        # Give more importance to the strongest matching chunk,
        # while also considering the overall document relevance.
        document_score = (
            0.70 * highest_score
            + 0.30 * average_score
        )

        document_scores.append({
            "filename": filename,
            "chunks": chunks,
            "score": document_score,
            "highest_score": highest_score
        })

    # Sort documents by relevance
    document_scores.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    # --------------------------------------------------
    # Select relevant documents
    # --------------------------------------------------

    best_score = document_scores[0]["score"]

    selected_documents = [
        document
        for document in document_scores
        if (
            document["score"]
            >= best_score - DOCUMENT_SCORE_MARGIN
        )
    ][:MAX_DOCUMENTS]

    # --------------------------------------------------
    # Collect selected chunks
    # --------------------------------------------------

    selected_chunks = []

    for document in selected_documents:

        selected_chunks.extend(
            document["chunks"]
        )

    # --------------------------------------------------
    # Build document context
    # --------------------------------------------------

    context = "\n\n".join(
        [
            f"Source: {result['filename']}\n"
            f"Chunk: {result['chunk_id']}\n"
            f"Content: {result['text']}"
            for result in selected_chunks
        ]
    )

    # --------------------------------------------------
    # Generate answer using Llama 3.2
    # --------------------------------------------------

    prompt = f"""
You are an AI Data Analyst assistant.

Answer the user's question using ONLY the provided document context.

Rules:
1. Do not invent facts.
2. Do not use outside knowledge.
3. If the context does not contain enough information, say:
   "I don't have enough information in the provided documents."
4. Keep the answer clear and concise.
5. Do not combine unrelated policy information.
6. Focus only on information that directly answers the user's question.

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

    answer = response["message"]["content"].strip()

    # --------------------------------------------------
    # Generate source citations
    # --------------------------------------------------

    sources = sorted({
        document["filename"]
        for document in selected_documents
    })

    citations = "\n\nSources:\n" + "\n".join(
        f"- {source}"
        for source in sources
    )

    return answer + citations


# --------------------------------------------------
# Main
# --------------------------------------------------

if __name__ == "__main__":

    question = input("Ask a question: ")

    answer = generate_answer(question)

    print("\nAnswer:")
    print(answer)
