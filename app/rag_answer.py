
# pyrefly: ignore [missing-import]

import logging
import time
from collections import defaultdict

from app.llm_client import generate_text, stream_text
from app.vector_store import search_documents

perf_logger = logging.getLogger("ai_analyst.perf")


RELEVANCE_THRESHOLD = 0.30
TOP_K = 4
MAX_DOCUMENTS = 2

# Minimum difference between the best document's score
# and another document's score for it to be selected.
DOCUMENT_SCORE_MARGIN = 0.08


def _prepare_rag_prompt(question, top_k=TOP_K):
    """Retrieve matching shared policy chunks and build the RAG prompt."""
    t_ret0 = time.perf_counter()
    results = search_documents(question, top_k=top_k)
    ret_ms = (time.perf_counter() - t_ret0) * 1000

    relevant_results = [
        result
        for result in results
        if result["score"] >= RELEVANCE_THRESHOLD
    ]

    if not relevant_results:
        return None, [], ret_ms

    grouped_documents = defaultdict(list)
    for result in relevant_results:
        grouped_documents[result["filename"]].append(result)

    document_scores = []
    for filename, chunks in grouped_documents.items():
        scores = [chunk["score"] for chunk in chunks]
        highest_score = max(scores)
        average_score = sum(scores) / len(scores)
        document_score = 0.70 * highest_score + 0.30 * average_score
        document_scores.append({
            "filename": filename,
            "chunks": chunks,
            "score": document_score,
            "highest_score": highest_score,
        })

    document_scores.sort(key=lambda item: item["score"], reverse=True)
    best_score = document_scores[0]["score"]
    selected_documents = [
        document
        for document in document_scores
        if document["score"] >= best_score - DOCUMENT_SCORE_MARGIN
    ][:MAX_DOCUMENTS]

    selected_chunks = []
    for document in selected_documents:
        selected_chunks.extend(document["chunks"])

    context = "\n\n".join(
        f"[{result['filename']} #{result['chunk_id']}]\n{result['text']}"
        for result in selected_chunks
    )

    prompt = (
        "Answer ONLY using the document context below. "
        "Be concise, factual, and do not invent information or combine unrelated policies.\n\n"
        f"CONTEXT:\n{context}\n\n"
        f"QUESTION: {question}\n\n"
        "ANSWER:"
    )
    sources = sorted({document["filename"] for document in selected_documents})
    return prompt, sources, ret_ms


def generate_answer(question, top_k=TOP_K):
    prompt, sources, ret_ms = _prepare_rag_prompt(question, top_k=top_k)
    if prompt is None:
        return "I don't have enough information in the provided documents."

    t_gen0 = time.perf_counter()
    answer = generate_text(
        prompt,
        temperature=0.0,
        max_output_tokens=180,
    )
    gen_ms = (time.perf_counter() - t_gen0) * 1000
    perf_logger.info(
        "rag_answer retrieval_ms=%.1f generation_ms=%.1f sources=%d",
        ret_ms,
        gen_ms,
        len(sources),
    )

    citations = "\n\nSources:\n" + "\n".join(f"- {source}" for source in sources)
    return answer + citations


def generate_answer_stream(question, top_k=TOP_K):
    """Stream Gemini RAG answer tokens live, then yield formatted citations."""
    prompt, sources, _ = _prepare_rag_prompt(question, top_k=top_k)
    if prompt is None:
        yield "I don't have enough information in the provided documents."
        return

    for token in stream_text(
        prompt,
        temperature=0.0,
        max_output_tokens=180,
    ):
        yield token

    if sources:
        yield "\n\nSources:\n" + "\n".join(f"- {source}" for source in sources)


# --------------------------------------------------
# Main
# --------------------------------------------------

if __name__ == "__main__":

    question = input("Ask a question: ")

    answer = generate_answer(question)

    print("\nAnswer:")
    print(answer)
