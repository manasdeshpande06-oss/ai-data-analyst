import logging
from typing import Optional
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from app.dashboard import router as dashboard_router

from app.csv_importer import CSVUploadError, ingest_csv_file
from app.schema_inspector import inspect_database
from app.intent_router import classify_intent_detailed
from app.query_pipeline import run_query_pipeline
from app.rag_answer import generate_answer
from app.hybrid_pipeline import run_hybrid_question


app = FastAPI(
    title="AI Data Analyst",
    description="Natural Language Data Analysis API",
    version="1.0.0"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(dashboard_router)


class QueryRequest(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=2000
    )
    dataset: Optional[str] = Field(
        default=None,
        max_length=100
    )


@app.get("/")
def home():
    return {
        "message": "AI Data Analyst API is running!",
        "status": "healthy"
    }


@app.post("/query")
def query_data(request: QueryRequest):

    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=422,
            detail="Question cannot be empty."
        )

    try:

        # STEP 1: Classify intent

        intent_result = classify_intent_detailed(question, dataset=request.dataset)
        intent = intent_result["intent"]

        # STEP 2: DATA

        if intent == "DATA":

            result = run_query_pipeline(question, dataset=request.dataset)

            if result.get("clarification_needed"):
                return {
                    "question": question,
                    "intent": "AMBIGUOUS",
                    "classification": intent_result,
                    "message": result["message"],
                    "candidate_tables": result.get("candidate_tables", []),
                }

            return {
                "question": question,
                "intent": intent,
                "classification": intent_result,
                "result": result
            }

        # STEP 3: DOCUMENT

        elif intent == "DOCUMENT":

            answer = generate_answer(question)

            return {
                "question": question,
                "intent": intent,
                "classification": intent_result,
                "answer": answer
            }

        # STEP 4: HYBRID

        elif intent == "HYBRID":

            result = run_hybrid_question(question)

            if "error" in result:
                raise HTTPException(
                    status_code=500,
                    detail=result["error"]
                )

            return {
                "question": question,
                "intent": intent,
                "classification": intent_result,
                "result": result
            }

        # STEP 5: AMBIGUOUS

        else:

            return {
                "question": question,
                "intent": "AMBIGUOUS",
                "classification": intent_result,
                "message": (
                    "Please ask a question about the business "
                    "data or company policies."
                )
            }

    except HTTPException:
        raise
    except Exception:
        import logging
        logging.exception("Unexpected error in query endpoint")

        raise HTTPException(
            status_code=500,
            detail="An internal error occurred. Please try again later."
        )


@app.post("/upload-csv")
def upload_csv(
    file: UploadFile = File(...),
    table_name: Optional[str] = Form(default=None),
):
    """Validate and ingest an uploaded CSV file into PostgreSQL."""
    try:
        return ingest_csv_file(file, custom_table_name=table_name)
    except CSVUploadError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
        )
    except Exception as exc:
        logging.error("Unexpected error in upload-csv endpoint: %s", type(exc).__name__)
        raise HTTPException(
            status_code=500,
            detail="An internal error occurred while uploading the CSV file."
        )


@app.get("/uploaded-tables")
def list_uploaded_tables():
    """List uploaded CSV datasets currently discoverable by the query pipeline."""
    try:
        schema = inspect_database()
        datasets = [
            {
                "table_name": name,
                "schema": info.get("schema", "uploaded"),
                "row_count": info.get("row_count", 0),
                "columns": [
                    {"name": col["name"], "type": col["type"]}
                    for col in info.get("columns", [])
                ],
            }
            for name, info in schema.items()
            if name.startswith("uploaded_") or info.get("schema") == "uploaded"
        ]
        return {"datasets": datasets}
    except Exception as exc:
        logging.error("Failed to list uploaded tables: %s", type(exc).__name__)
        raise HTTPException(
            status_code=500,
            detail="Unable to inspect uploaded datasets."
        )