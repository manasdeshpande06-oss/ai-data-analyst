from app.data_pipeline import run_data_question
from app.rag_answer import generate_answer
from app.hybrid_decomposer import decompose_hybrid_question
from app.hybrid_answer import generate_hybrid_answer


def run_hybrid_question(question):

    print("\n" + "=" * 70)
    print("HYBRID ANALYSIS")
    print("=" * 70)

    # --------------------------------------------------
    # STEP 1: Decompose the hybrid question
    # --------------------------------------------------

    print("\n[1] Decomposing hybrid question...")

    decomposition = decompose_hybrid_question(question)

    if "error" in decomposition:
        return {
            "error": decomposition["error"]
        }

    data_question = decomposition["data_question"]
    document_question = decomposition["document_question"]

    print("\nData Question:")
    print(data_question)

    print("\nDocument Question:")
    print(document_question)

    # --------------------------------------------------
    # STEP 2: Run database analysis
    # --------------------------------------------------

    print("\n[2] Running database analysis...")

    data_result = run_data_question(data_question)

    if "error" in data_result:
        return {
            "error": "Database analysis failed.",
            "data_result": data_result
        }

    print("\nDatabase analysis completed.")

    # --------------------------------------------------
    # STEP 3: Run document analysis
    # --------------------------------------------------

    print("\n[3] Running document analysis...")

    document_answer = generate_answer(document_question)

    print("\nDocument analysis completed.")

    # --------------------------------------------------
    # STEP 4: Generate final hybrid answer
    # --------------------------------------------------

    print("\n[4] Generating final hybrid answer...")

    final_answer = generate_hybrid_answer(
        question,
        data_result,
        document_answer
    )

    print("\nFinal hybrid answer:")
    print(final_answer)

    # --------------------------------------------------
    # STEP 5: Return combined result
    # --------------------------------------------------

    return {
        "data_question": data_question,
        "document_question": document_question,
        "data_result": data_result,
        "document_answer": document_answer,
        "final_answer": final_answer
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