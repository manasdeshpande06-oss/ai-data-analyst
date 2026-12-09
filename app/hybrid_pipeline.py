from concurrent.futures import ThreadPoolExecutor
import logging
import time

from app.data_pipeline import run_data_question
from app.rag_answer import generate_answer
from app.hybrid_decomposer import decompose_hybrid_question
from app.hybrid_answer import generate_hybrid_answer, generate_hybrid_answer_stream

perf_logger = logging.getLogger("ai_analyst.perf")


def prepare_hybrid_branches(
    question,
    dataset=None,
    user_context=None,
    allowed_uploaded_tables=None,
):
    """Decompose a hybrid question and run database and document branches concurrently."""
    decomposition = decompose_hybrid_question(question)
    if "error" in decomposition:
        return {"error": decomposition["error"]}

    data_question = decomposition["data_question"]
    document_question = decomposition["document_question"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        data_future = executor.submit(
            run_data_question,
            data_question,
            dataset=dataset,
            user_context=user_context,
            allowed_uploaded_tables=allowed_uploaded_tables,
        )
        doc_future = executor.submit(generate_answer, document_question)
        data_result = data_future.result()
        document_answer = doc_future.result()

    if data_result.get("clarification_needed"):
        return {
            "clarification_needed": True,
            "message": data_result.get("message") or "Please specify which dataset you want to query.",
            "candidate_tables": data_result.get("candidate_tables", []),
        }

    if "error" in data_result:
        return {
            "error": data_result["error"],
            "data_result": data_result,
        }

    return {
        "data_question": data_question,
        "document_question": document_question,
        "data_result": data_result,
        "document_answer": document_answer,
    }


def run_hybrid_question(
    question,
    dataset=None,
    user_context=None,
    allowed_uploaded_tables=None,
):
    t0 = time.perf_counter()
    branches = prepare_hybrid_branches(
        question,
        dataset=dataset,
        user_context=user_context,
        allowed_uploaded_tables=allowed_uploaded_tables,
    )
    if "error" in branches:
        return branches

    t_synth0 = time.perf_counter()
    final_answer = generate_hybrid_answer(
        question,
        branches["data_result"],
        branches["document_answer"],
    )
    synth_ms = (time.perf_counter() - t_synth0) * 1000
    total_ms = (time.perf_counter() - t0) * 1000
    perf_logger.info(
        "hybrid_pipeline synthesis_ms=%.1f total_ms=%.1f",
        synth_ms,
        total_ms,
    )

    return {
        "data_question": branches["data_question"],
        "document_question": branches["document_question"],
        "data_result": branches["data_result"],
        "document_answer": branches["document_answer"],
        "final_answer": final_answer,
    }


# ------------------------------------------------------
# MAIN
# ------------------------------------------------------

if __name__ == "__main__":

    question = input("\nEnter a hybrid question: ")

    result = run_hybrid_question(question)

    print("\n" + "=" * 70)
    print("FINAL HYBRID RESULT")
    print("=" * 70)

    if "error" in result:
        print("\nError:")
        print(result["error"])

    else:

        print("\nData Question:")
        print(result.get("data_question"))

        print("\nDocument Question:")
        print(result.get("document_question"))

        print("\nDatabase Result:")

        if "data_result" in result:
            data_result = result["data_result"]

            print("\nSQL:")
            print(data_result.get("sql"))

            print("\nRows:")
            for row in data_result.get("rows", []):
                print(row)

        print("\nDocument Answer:")
        print(result.get("document_answer"))

        print("\nFinal Answer:")
        print(result.get("final_answer"))
