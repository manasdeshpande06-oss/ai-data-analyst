import json
import logging
import os
import time
from typing import Optional
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.auth import AUTH_ROUTER, get_current_user, verify_csrf
from app.dashboard import router as dashboard_router
from app.datasets_store import (
    get_authorized_uploaded_tables,
    list_user_datasets,
    resolve_authorized_dataset,
    user_context_from_user,
)
from app.csv_importer import CSVUploadError, ingest_csv_file
from app.intent_router import classify_intent_detailed
from app.llm_client import LLMError
from app.insight_generator import generate_insights
from app.query_pipeline import prepare_data_payload, run_query_pipeline
from app.rag_answer import generate_answer, generate_answer_stream
from app.hybrid_pipeline import prepare_hybrid_branches, run_hybrid_question
from app.hybrid_answer import generate_hybrid_answer_stream


app = FastAPI(
    title="AI Data Analyst",
    description="Natural Language Data Analysis API",
    version="2.0.0"
)
_raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
_allowed_origins = [origin.strip() for origin in _raw_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "Authorization"],
)
app.include_router(AUTH_ROUTER)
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


def _resolve_query_scope(current_user: dict, dataset_ref: Optional[str]):
    """Resolve physical dataset target and authorized table scope for query endpoints."""
    resolved_ds = resolve_authorized_dataset(current_user, dataset_ref, allow_none=True)
    if resolved_ds is None:
        return None, None, get_authorized_uploaded_tables(current_user)
    if resolved_ds["dataset_type"] == "demo":
        return resolved_ds, "ecommerce", set()
    phys = resolved_ds["physical_table_name"]
    return resolved_ds, phys, {phys}


@app.post("/query")
def query_data(
    request: QueryRequest,
    current_user: dict = Depends(verify_csrf),
):

    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=422,
            detail="Question cannot be empty."
        )

    try:
        t_req0 = time.perf_counter()
        _, resolved_phys, allowed_uploaded = _resolve_query_scope(current_user, request.dataset)
        user_context = user_context_from_user(current_user)

        # STEP 1: Classify intent

        t_intent0 = time.perf_counter()
        intent_result = classify_intent_detailed(
            question,
            dataset=resolved_phys,
            allowed_uploaded_tables=allowed_uploaded,
        )
        intent = intent_result["intent"]
        intent_ms = (time.perf_counter() - t_intent0) * 1000
        perf_logger = logging.getLogger("ai_analyst.perf")

        # STEP 2: DATA

        if intent == "DATA":

            result = run_query_pipeline(
                question,
                dataset=resolved_phys,
                user_context=user_context,
                allowed_uploaded_tables=allowed_uploaded,
            )
            total_ms = (time.perf_counter() - t_req0) * 1000
            perf_logger.info("query_endpoint intent=DATA intent_ms=%.1f total_ms=%.1f", intent_ms, total_ms)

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
            total_ms = (time.perf_counter() - t_req0) * 1000
            perf_logger.info("query_endpoint intent=DOCUMENT intent_ms=%.1f total_ms=%.1f", intent_ms, total_ms)

            return {
                "question": question,
                "intent": intent,
                "classification": intent_result,
                "document_scope": "shared_policy",
                "answer": answer
            }

        # STEP 4: HYBRID

        elif intent == "HYBRID":

            result = run_hybrid_question(
                question,
                dataset=resolved_phys,
                user_context=user_context,
                allowed_uploaded_tables=allowed_uploaded,
            )
            total_ms = (time.perf_counter() - t_req0) * 1000
            perf_logger.info("query_endpoint intent=HYBRID intent_ms=%.1f total_ms=%.1f", intent_ms, total_ms)

            if "error" in result:
                raise HTTPException(
                    status_code=500,
                    detail=result["error"]
                )

            return {
                "question": question,
                "intent": intent,
                "classification": intent_result,
                "document_scope": "shared_policy",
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

    except LLMError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
        ) from exc
    except HTTPException:
        raise
    except Exception:
        logging.exception("Unexpected error in query endpoint")

        raise HTTPException(
            status_code=500,
            detail="An internal error occurred. Please try again later."
        )


def _format_sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, default=str)}\n\n"


@app.post("/query/stream")
def query_data_stream(
    request: QueryRequest,
    current_user: dict = Depends(verify_csrf),
):
    """Stream Server-Sent Events (phase, metadata, live LLM tokens, done) cleanly."""
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question cannot be empty.")

    _, resolved_phys, allowed_uploaded = _resolve_query_scope(current_user, request.dataset)
    user_context = user_context_from_user(current_user)

    def event_stream():
        try:
            yield _format_sse("phase", {"phase": "classifying", "message": "Understanding question..."})
            intent_result = classify_intent_detailed(
                question,
                dataset=resolved_phys,
                allowed_uploaded_tables=allowed_uploaded,
            )
            intent = intent_result["intent"]

            if intent == "DATA":
                yield _format_sse("phase", {"phase": "sql", "message": "Generating and running SQL..."})
                payload = prepare_data_payload(
                    question,
                    dataset=resolved_phys,
                    user_context=user_context,
                    allowed_uploaded_tables=allowed_uploaded,
                )
                if payload.get("clarification_needed"):
                    ambig = {
                        "question": question,
                        "intent": "AMBIGUOUS",
                        "classification": intent_result,
                        "message": payload["message"],
                        "candidate_tables": payload.get("candidate_tables", []),
                    }
                    yield _format_sse("done", ambig)
                    return

                if "error" in payload:
                    yield _format_sse("done", {
                        "question": question,
                        "intent": "DATA",
                        "classification": intent_result,
                        "result": payload,
                    })
                    return

                yield _format_sse("metadata", {
                    "question": question,
                    "intent": "DATA",
                    "classification": intent_result,
                    "result": {**payload, "insights": ""},
                })
                insights = generate_insights(question, payload["result_facts"])
                if insights:
                    yield _format_sse("token", {"token": insights})
                payload["insights"] = insights
                yield _format_sse("done", {
                    "question": question,
                    "intent": "DATA",
                    "classification": intent_result,
                    "result": payload,
                })
                return

            if intent == "DOCUMENT":
                yield _format_sse("phase", {"phase": "rag", "message": "Searching policy documents..."})
                yield _format_sse("metadata", {
                    "question": question,
                    "intent": "DOCUMENT",
                    "classification": intent_result,
                    "document_scope": "shared_policy",
                    "answer": "",
                })
                chunks = []
                for token in generate_answer_stream(question):
                    chunks.append(token)
                    yield _format_sse("token", {"token": token})
                full_answer = "".join(chunks).strip()
                yield _format_sse("done", {
                    "question": question,
                    "intent": "DOCUMENT",
                    "classification": intent_result,
                    "document_scope": "shared_policy",
                    "answer": full_answer,
                })
                return

            if intent == "HYBRID":
                yield _format_sse("phase", {"phase": "hybrid", "message": "Analyzing database and policy documents..."})
                branches = prepare_hybrid_branches(
                    question,
                    dataset=resolved_phys,
                    user_context=user_context,
                    allowed_uploaded_tables=allowed_uploaded,
                )
                if "error" in branches:
                    yield _format_sse("error", {"detail": branches["error"]})
                    return

                yield _format_sse("metadata", {
                    "question": question,
                    "intent": "HYBRID",
                    "classification": intent_result,
                    "document_scope": "shared_policy",
                    "result": {
                        "data_question": branches["data_question"],
                        "document_question": branches["document_question"],
                        "data_result": branches["data_result"],
                        "document_answer": branches["document_answer"],
                        "final_answer": "",
                    },
                })
                chunks = []
                for token in generate_hybrid_answer_stream(
                    question,
                    branches["data_result"],
                    branches["document_answer"],
                ):
                    chunks.append(token)
                    yield _format_sse("token", {"token": token})
                final_answer = "".join(chunks).strip()
                yield _format_sse("done", {
                    "question": question,
                    "intent": "HYBRID",
                    "classification": intent_result,
                    "document_scope": "shared_policy",
                    "result": {
                        **branches,
                        "final_answer": final_answer,
                    },
                })
                return

            yield _format_sse("done", {
                "question": question,
                "intent": "AMBIGUOUS",
                "classification": intent_result,
                "message": "Please ask a question about the business data or company policies.",
            })
        except LLMError as exc:
            yield _format_sse("error", {"detail": exc.detail, "status_code": exc.status_code})
        except HTTPException as exc:
            yield _format_sse("error", {"detail": exc.detail})
        except Exception:
            logging.exception("Unexpected error in query stream endpoint")
            yield _format_sse("error", {"detail": "An internal error occurred. Please try again later."})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/upload-csv")
def upload_csv(
    file: UploadFile = File(...),
    table_name: Optional[str] = Form(default=None),
    current_user: dict = Depends(verify_csrf),
):
    """Validate and ingest an uploaded CSV file into PostgreSQL for current_user."""
    try:
        return ingest_csv_file(
            file,
            custom_table_name=table_name,
            owner_user_id=current_user["user_id"],
        )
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
def list_uploaded_tables(current_user: dict = Depends(get_current_user)):
    """List uploaded CSV datasets authorized for the authenticated user."""
    try:
        datasets = [
            ds for ds in list_user_datasets(current_user)
            if ds.get("type") != "ecommerce"
        ]
        return {"datasets": datasets}
    except Exception as exc:
        logging.error("Failed to list uploaded tables: %s", type(exc).__name__)
        raise HTTPException(
            status_code=500,
            detail="Unable to inspect uploaded datasets."
        )