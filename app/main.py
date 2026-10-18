from fastapi import FastAPI
from pydantic import BaseModel

from app.intent_router import classify_intent
from app.query_pipeline import run_query_pipeline
from app.rag_answer import generate_answer
from app.hybrid_pipeline import run_hybrid_question


app = FastAPI(
    title="AI Data Analyst",
    description="Natural Language Data Analysis API",
    version="1.0.0"
)


class QueryRequest(BaseModel):
    question: str


@app.get("/")
def home():
    return {
        "message": "AI Data Analyst API is running!"
    }


@app.post("/query")
def query_data(request: QueryRequest):

    question = request.question

    # --------------------------------------------------
    # STEP 1: Classify user intent
    # --------------------------------------------------

    intent = classify_intent(question)

    # --------------------------------------------------
    # DATA
    # --------------------------------------------------

    if intent == "DATA":

        result = run_query_pipeline(question)

        return {
            "question": question,
            "intent": "DATA",
            "result": result
        }

    # --------------------------------------------------
    # DOCUMENT
    # --------------------------------------------------

    elif intent == "DOCUMENT":

        answer = generate_answer(question)

        return {
            "question": question,
            "intent": "DOCUMENT",
            "answer": answer
        }

    # --------------------------------------------------
    # HYBRID
    # --------------------------------------------------

    elif intent == "HYBRID":

        result = run_hybrid_question(question)

        return {
            "question": question,
            "intent": "HYBRID",
            "result": result
        }

    # --------------------------------------------------
    # AMBIGUOUS
    # --------------------------------------------------

    else:

        return {
            "question": question,
            "intent": "AMBIGUOUS",
            "message": (
                "Please ask a question about the business "
                "data or company policies."
            )
        }