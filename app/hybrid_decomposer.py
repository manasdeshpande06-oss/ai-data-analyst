from ollama import chat
import json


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

    response = chat(
        model="llama3.2:3b",
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ],
        options={
            "temperature": 0,
            "num_predict": 140,
        },
        keep_alive="10m",
        format="json"
    )
    content = response["message"]["content"].strip()

    print("\nRAW LLM RESPONSE:")
    print(repr(content))

    # Remove markdown code fences if the model adds them
    if content.startswith("```"):
        lines = content.splitlines()

        if lines and lines[0].startswith("```"):
            lines = lines[1:]

        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]

        content = "\n".join(lines).strip()

    # Find the JSON object if the model added extra text
    start = content.find("{")
    end = content.rfind("}")

    if start == -1 or end == -1:
        return {
            "error": "Could not find JSON object in decomposer response.",
            "raw_response": content
        }

    json_content = content[start:end + 1]

    try:
        result = json.loads(json_content)

    except json.JSONDecodeError as e:
        return {
            "error": "Could not parse the decomposer response.",
            "raw_response": content,
            "json_error": str(e)
        }

    if "data_question" not in result:
        return {
            "error": "Decomposer response is missing data_question.",
            "raw_response": content
        }

    if "document_question" not in result:
        return {
            "error": "Decomposer response is missing document_question.",
            "raw_response": content
        }

    return {
        "data_question": result["data_question"],
        "document_question": result["document_question"]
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