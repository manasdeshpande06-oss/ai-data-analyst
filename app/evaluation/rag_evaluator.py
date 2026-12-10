"""RAG retrieval and answer groundedness/correctness evaluator for Datrix."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

from app.llm_client import generate_json, get_gemini_model
from app.rag_answer import (
    TOP_K,
    _prepare_rag_prompt,
    generate_answer,
)
from app.vector_store import (
    INDEX_PATH,
    METADATA_PATH,
    MODEL_NAME as EMBEDDING_MODEL_NAME,
    _get_cached_index_and_chunks,
    search_documents,
)

RAG_BENCHMARK_PATH = Path(__file__).parent / "rag_benchmark.json"
RAG_REPORT_PATH = Path(__file__).parent / "rag_evaluation_report.json"

JUDGE_PROMPT_TEMPLATE = """You are a strict RAG evaluation judge.
Evaluate the GENERATED ANSWER against:
1. RETRIEVED CONTEXT (the only factual context the model was allowed to use).
2. EXPECTED SUPPORTING INFO (reference facts required to answer the question).

Return valid JSON with exact keys:
{{
  "grounded_in_context": true or false,
  "answer_correct": true or false,
  "rationale": "short 1-2 sentence explanation"
}}

Grading rules:
- "grounded_in_context" is true ONLY if all factual claims in GENERATED ANSWER are supported by RETRIEVED CONTEXT without fabricated numbers, timeframes, or policies.
- "answer_correct" is true ONLY if GENERATED ANSWER accurately addresses the QUESTION and captures the substance of EXPECTED SUPPORTING INFO (minor wording differences are acceptable).
- Ignore the trailing "Sources:" citation list when checking claims in the answer body.

QUESTION:
{question}

EXPECTED SUPPORTING INFO:
{expected_supporting_info}

RETRIEVED CONTEXT:
{retrieved_context}

GENERATED ANSWER:
{generated_answer}
"""


def load_rag_benchmark(path: Path = RAG_BENCHMARK_PATH) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def compute_retrieval_metrics(retrieved_chunks: list[dict], expected_document: str) -> dict:
    """Compute Recall@3, Recall@5, and Reciprocal Rank (top-5) from search_documents output."""
    top3_docs = [chunk.get("filename") for chunk in retrieved_chunks[:3]]
    top5_docs = [chunk.get("filename") for chunk in retrieved_chunks[:5]]

    recall_at_3 = expected_document in top3_docs
    recall_at_5 = expected_document in top5_docs

    reciprocal_rank = 0.0
    first_rank = None
    for idx, filename in enumerate(top5_docs, start=1):
        if filename == expected_document:
            first_rank = idx
            reciprocal_rank = 1.0 / idx
            break

    return {
        "recall_at_3": recall_at_3,
        "recall_at_5": recall_at_5,
        "reciprocal_rank": reciprocal_rank,
        "first_relevant_rank": first_rank,
        "top5_chunks": [
            {
                "rank": idx,
                "filename": chunk.get("filename"),
                "chunk_id": chunk.get("chunk_id"),
                "score": round(float(chunk.get("score", 0.0)), 4),
            }
            for idx, chunk in enumerate(retrieved_chunks[:5], start=1)
        ],
    }


def evaluate_deterministic_answer_criteria(
    answer_text: str,
    expected_document: str,
    required_key_concepts: list[str],
) -> dict:
    """Evaluate cited document presence and required key-concept coverage without LLM."""
    text = answer_text or ""
    body, _, sources_section = text.partition("\n\nSources:")
    cited_sources = [
        line.lstrip("- ").strip()
        for line in sources_section.splitlines()
        if line.strip().startswith("-")
    ]
    citation_match = expected_document in cited_sources

    body_lower = body.lower()
    matched_concepts = [
        concept for concept in required_key_concepts
        if concept.lower() in body_lower
    ]
    total_concepts = len(required_key_concepts)
    concept_coverage = (len(matched_concepts) / total_concepts) if total_concepts else 1.0
    criteria_passed = citation_match and concept_coverage >= 0.5

    return {
        "cited_sources": cited_sources,
        "citation_match": citation_match,
        "matched_key_concepts": matched_concepts,
        "total_key_concepts": total_concepts,
        "key_concept_coverage": round(concept_coverage, 4),
        "deterministic_criteria_passed": criteria_passed,
    }


def evaluate_with_llm_judge(
    question: str,
    expected_supporting_info: str,
    retrieved_context: str,
    generated_answer: str,
) -> dict:
    """Evaluate answer groundedness and correctness using Gemini LLM-as-a-Judge."""
    prompt = JUDGE_PROMPT_TEMPLATE.format(
        question=question,
        expected_supporting_info=expected_supporting_info,
        retrieved_context=retrieved_context or "(none retrieved)",
        generated_answer=generated_answer,
    )
    try:
        verdict = generate_json(prompt, temperature=0.0, max_output_tokens=200)
        if not isinstance(verdict, dict):
            return {
                "judge_status": "judge_error",
                "grounded_in_context": None,
                "answer_correct": None,
                "judge_rationale": "Judge did not return a JSON object.",
            }
        if "grounded_in_context" not in verdict or "answer_correct" not in verdict:
            return {
                "judge_status": "judge_error",
                "grounded_in_context": None,
                "answer_correct": None,
                "judge_rationale": "Judge JSON omitted required boolean fields.",
            }
        return {
            "judge_status": "evaluated",
            "grounded_in_context": bool(verdict["grounded_in_context"]),
            "answer_correct": bool(verdict["answer_correct"]),
            "judge_rationale": str(verdict.get("rationale") or "").strip(),
        }
    except Exception as exc:
        return {
            "judge_status": "judge_error",
            "grounded_in_context": None,
            "answer_correct": None,
            "judge_rationale": f"{type(exc).__name__}: {exc}",
        }


def summarize_rag_results(case_results: list[dict], vector_db_info: dict) -> dict:
    """Aggregate RAG retrieval and answer evaluation metrics across all cases."""
    total = len(case_results)

    retrieval_evaluated = [c for c in case_results if c.get("retrieval_status") == "ok"]
    retrieval_errors = sum(1 for c in case_results if c.get("retrieval_status") != "ok")

    r3_hits = sum(1 for c in retrieval_evaluated if c.get("recall_at_3"))
    r5_hits = sum(1 for c in retrieval_evaluated if c.get("recall_at_5"))
    retrieval_failures = total - r5_hits
    mrr = round(
        (sum(c.get("reciprocal_rank", 0.0) for c in case_results) / total) if total else 0.0,
        4,
    )
    pipeline_source_hits = sum(
        1 for c in case_results if c.get("pipeline_selected_expected_doc")
    )

    answer_ok = [c for c in case_results if c.get("answer_status") == "generated"]
    answer_failures = sum(1 for c in case_results if c.get("answer_status") == "answer_generation_failure")
    answer_skipped = sum(1 for c in case_results if c.get("answer_status") == "skipped")
    citation_hits = sum(1 for c in answer_ok if c.get("citation_match"))
    det_pass = sum(1 for c in answer_ok if c.get("deterministic_criteria_passed"))
    avg_concept_cov = round(
        (sum(c.get("key_concept_coverage", 0.0) for c in case_results) / total) if total else 0.0,
        4,
    )

    judge_ok = [c for c in case_results if c.get("judge_status") == "evaluated"]
    judge_failures = sum(1 for c in case_results if c.get("judge_status") == "judge_error")
    judge_skipped = sum(1 for c in case_results if c.get("judge_status") == "skipped_no_answer")
    grounded_hits = sum(1 for c in judge_ok if c.get("grounded_in_context"))
    correct_hits = sum(1 for c in judge_ok if c.get("answer_correct"))

    return {
        "evaluation_date": datetime.now(timezone.utc).isoformat(),
        "gemini_model": get_gemini_model(),
        "embedding_model": EMBEDDING_MODEL_NAME,
        "vector_db": vector_db_info,
        "total_questions": total,
        "retrieval": {
            "retrieval_errors": retrieval_errors,
            "retrieval_failures_at_5": retrieval_failures,
            "recall_at_3_pct": round((r3_hits / total * 100) if total else 0.0, 2),
            "recall_at_5_pct": round((r5_hits / total * 100) if total else 0.0, 2),
            "mrr": mrr,
            "pipeline_source_match_pct": round((pipeline_source_hits / total * 100) if total else 0.0, 2),
        },
        "answer_deterministic": {
            "answer_evaluated": len(answer_ok),
            "answer_generation_failures": answer_failures,
            "answer_skipped": answer_skipped,
            "citation_match_pct": round((citation_hits / total * 100) if total else 0.0, 2),
            "deterministic_criteria_pass_pct": round((det_pass / total * 100) if total else 0.0, 2),
            "avg_key_concept_coverage": avg_concept_cov,
        },
        "answer_llm_judge": {
            "method": "Gemini LLM-as-a-Judge (binary grounded_in_context & answer_correct against retrieved chunks and expected supporting info)",
            "judge_evaluated": len(judge_ok),
            "judge_failures": judge_failures,
            "judge_skipped": judge_skipped,
            "groundedness_rate_over_all_pct": round((grounded_hits / total * 100) if total else 0.0, 2),
            "answer_correctness_over_all_pct": round((correct_hits / total * 100) if total else 0.0, 2),
            "groundedness_rate_over_judged_pct": round((grounded_hits / len(judge_ok) * 100) if judge_ok else 0.0, 2),
            "answer_correctness_over_judged_pct": round((correct_hits / len(judge_ok) * 100) if judge_ok else 0.0, 2),
        },
        "results": case_results,
    }


def run_rag_evaluation(
    benchmark_path: Path = RAG_BENCHMARK_PATH,
    report_path: Path = RAG_REPORT_PATH,
    run_llm: bool = True,
    request_delay: float = 0.0,
) -> dict:
    cases = load_rag_benchmark(benchmark_path)

    vector_db_info = {
        "index_path": str(INDEX_PATH),
        "metadata_path": str(METADATA_PATH),
    }
    try:
        index, chunks = _get_cached_index_and_chunks()
        vector_db_info["vector_count"] = int(index.ntotal)
        vector_db_info["chunk_count"] = len(chunks)
        vector_db_info["documents"] = sorted({c.get("filename") for c in chunks if c.get("filename")})
        vector_db_info["index_modified_utc"] = datetime.fromtimestamp(
            INDEX_PATH.stat().st_mtime, tz=timezone.utc
        ).isoformat()
    except Exception as exc:
        vector_db_info["error"] = f"{type(exc).__name__}: {exc}"

    print("\n" + "=" * 72)
    print("DATRIX — RAG RETRIEVAL & ANSWER EVALUATION")
    print("=" * 72)
    print(f"Benchmark questions: {len(cases)} | LLM evaluation enabled: {run_llm}")

    case_results = []
    for case in cases:
        cid = case["id"]
        question = case["question"]
        expected_doc = case["expected_document"]
        print(f"\nRAG Case {cid:02d} [{case.get('difficulty', 'unknown')}]: {question}")

        record = {
            "id": cid,
            "question": question,
            "difficulty": case.get("difficulty", "unknown"),
            "expected_document": expected_doc,
            "expected_supporting_info": case["expected_supporting_info"],
        }

        # 1. Independent Retrieval Evaluation (Recall@3, Recall@5, MRR)
        try:
            top5_chunks = search_documents(question, top_k=5)
            ret_metrics = compute_retrieval_metrics(top5_chunks, expected_doc)
            record["retrieval_status"] = "ok"
            record.update(ret_metrics)

            prompt, pipeline_sources, _ = _prepare_rag_prompt(question, top_k=TOP_K)
            record["pipeline_selected_sources"] = pipeline_sources
            record["pipeline_selected_expected_doc"] = expected_doc in pipeline_sources
            if prompt and "CONTEXT:\n" in prompt and "\n\nQUESTION:" in prompt:
                retrieved_context = prompt.split("CONTEXT:\n", 1)[1].rsplit("\n\nQUESTION:", 1)[0].strip()
            else:
                retrieved_context = "\n\n".join(
                    f"[{c.get('filename')} #{c.get('chunk_id')}]\n{c.get('text')}"
                    for c in top5_chunks
                )
            print(
                f"Retrieval: Recall@3={record['recall_at_3']} | Recall@5={record['recall_at_5']} | "
                f"Rank={record['first_relevant_rank']} | PipelineSources={pipeline_sources}"
            )
        except Exception as exc:
            record["retrieval_status"] = "retrieval_error"
            record["retrieval_error"] = f"{type(exc).__name__}: {exc}"
            record["recall_at_3"] = False
            record["recall_at_5"] = False
            record["reciprocal_rank"] = 0.0
            record["pipeline_selected_expected_doc"] = False
            retrieved_context = ""
            print(f"Retrieval: ERROR ({record['retrieval_error']})")

        # 2. Answer Generation + Deterministic & LLM-as-a-Judge Evaluation
        if not run_llm or record["retrieval_status"] != "ok":
            record["answer_status"] = "skipped"
            record["judge_status"] = "skipped_no_answer"
            case_results.append(record)
            continue

        try:
            answer = generate_answer(question, top_k=TOP_K)
            if request_delay > 0:
                time.sleep(request_delay)
            record["answer_status"] = "generated"
            record["generated_answer"] = answer
            det_metrics = evaluate_deterministic_answer_criteria(
                answer,
                expected_doc,
                case.get("required_key_concepts", []),
            )
            record.update(det_metrics)

            judge_metrics = evaluate_with_llm_judge(
                question=question,
                expected_supporting_info=case["expected_supporting_info"],
                retrieved_context=retrieved_context,
                generated_answer=answer,
            )
            if request_delay > 0:
                time.sleep(request_delay)
            record.update(judge_metrics)
            print(
                f"Answer: Cited={record['citation_match']} | KeyCov={record['key_concept_coverage']:.2f} | "
                f"Judge=({record['judge_status']}, grounded={record['grounded_in_context']}, correct={record['answer_correct']})"
            )
        except Exception as exc:
            record["answer_status"] = "answer_generation_failure"
            record["answer_error"] = f"{type(exc).__name__}: {exc}"
            record["judge_status"] = "skipped_no_answer"
            print(f"Answer: FAILED ({record['answer_error']})")

        case_results.append(record)

    report = summarize_rag_results(case_results, vector_db_info=vector_db_info)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    ret = report["retrieval"]
    det = report["answer_deterministic"]
    jdg = report["answer_llm_judge"]

    print("\n" + "=" * 72)
    print("RAG EVALUATION SUMMARY")
    print("=" * 72)
    print(f"Evaluation date:              {report['evaluation_date']}")
    print(f"Embedding model:              {report['embedding_model']}")
    print(f"Gemini model:                 {report['gemini_model']}")
    print(f"Total questions:              {report['total_questions']}")
    print("--- Retrieval (Independent of LLM) ---")
    print(f"Recall@3:                     {ret['recall_at_3_pct']:.2f}%")
    print(f"Recall@5:                     {ret['recall_at_5_pct']:.2f}%")
    print(f"MRR (top-5):                  {ret['mrr']:.4f}")
    print(f"Retrieval failures (@5):      {ret['retrieval_failures_at_5']}")
    print(f"Pipeline source match:        {ret['pipeline_source_match_pct']:.2f}%")
    print("--- Answer Generation & Deterministic Checks ---")
    print(f"Answer evaluated / failures:  {det['answer_evaluated']} / {det['answer_generation_failures']} (skipped={det['answer_skipped']})")
    print(f"Citation match rate:          {det['citation_match_pct']:.2f}%")
    print(f"Deterministic criteria pass:  {det['deterministic_criteria_pass_pct']:.2f}%")
    print(f"Avg key-concept coverage:     {det['avg_key_concept_coverage']:.4f}")
    print("--- LLM-as-a-Judge Groundedness & Correctness ---")
    print(f"Judge evaluated / failures:   {jdg['judge_evaluated']} / {jdg['judge_failures']} (skipped={jdg['judge_skipped']})")
    print(f"Groundedness (all cases):     {jdg['groundedness_rate_over_all_pct']:.2f}%")
    print(f"Answer correctness (all):     {jdg['answer_correctness_over_all_pct']:.2f}%")
    print(f"\nReport saved to: {report_path}")
    print("=" * 72)

    return report


if __name__ == "__main__":
    args = sys.argv[1:]
    retrieval_only = "--retrieval-only" in args
    delay = 4.2
    if "--delay" in args:
        idx = args.index("--delay")
        if idx + 1 < len(args):
            delay = max(0.0, float(args[idx + 1]))
    summary = run_rag_evaluation(
        run_llm=not retrieval_only,
        request_delay=0.0 if retrieval_only else delay,
    )
    if summary["retrieval"]["retrieval_errors"] == summary["total_questions"] and summary["total_questions"] > 0:
        sys.exit(1)
