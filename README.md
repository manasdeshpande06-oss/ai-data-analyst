# Datrix

### AI-Powered Data Analytics Platform — From Natural Language to Actionable Insights

An AI-powered analytics platform that transforms natural-language questions into validated PostgreSQL queries, retrieves grounded answers from business documents via RAG, streams real-time responses, and generates dataset-aware dashboards with multi-user Row-Level Security (RLS) isolation.

**Gemini API | Text-to-SQL | RAG & FAISS | PostgreSQL + RLS | FastAPI | Next.js 16**

[Live Application](https://datrix-alpha.vercel.app) · [GitHub Repository](https://github.com/manasdeshpande06-oss/ai-data-analyst)

---

## Project Overview

Traditional data analysis often requires users to know SQL, understand relational database schemas, and switch between BI dashboards and scattered policy documents before they can answer everyday business questions.

**Datrix unifies structured and unstructured analytics in a single workspace.**

Authenticated users can explore the built-in e-commerce database or upload their own CSV datasets, inspect auto-generated KPIs and interactive visualizations, ask analytical or policy questions in plain English with live Server-Sent Events (SSE) streaming, and combine quantitative database metrics with company policy guidelines in hybrid queries.

---

## Key Capabilities

### 1. Natural Language to SQL Analytics
- Converts business questions into PostgreSQL queries using Google Gemini.
- Uses schema-aware query generation with PostgreSQL AST validation.
- Executes queries with read-only database permissions, statement timeouts, and row limits.
- Generates data-backed insights and interactive visualizations.

### 2. Intelligent Data Ingestion
- Upload CSV datasets and automatically create queryable PostgreSQL tables.
- Infers column types and date formats across entire columns.
- Preserves identifiers such as ZIP codes and SKUs while safely handling ambiguous dates.
- Supports datasets up to 100,000 rows and 10 MB per upload.

### 3. Document Intelligence with RAG
- Retrieves relevant information from business policy documents using FAISS vector search.
- Uses `all-MiniLM-L6-v2` embeddings and Google Gemini to generate context-grounded answers.
- Streams responses in real time, with lazy-loaded embedding models to reduce unnecessary resource usage.

### 4. Hybrid Analytics & Multi-User Workspace
- Routes questions across structured data, business documents, and hybrid analytical queries.
- Combines database results with policy context to answer questions requiring both quantitative and textual information.
- Provides an interactive workspace with Overview, AI Analyst, Data Explorer, and Business Insights views.
- Implements authentication, CSRF protection, and PostgreSQL Row-Level Security for uploaded dataset isolation.

## System Architecture

Datrix follows a modular, API-driven architecture connecting the frontend, backend processing pipelines, and external data services.

```mermaid
flowchart TB
    USER([User])

    subgraph FRONTEND["Frontend · Vercel"]
        UI["Next.js 16<br/>React · TypeScript"]
        PROXY["Next.js API Proxy"]
        UI <--> PROXY
    end

    subgraph BACKEND["Backend · Vercel"]
        API["FastAPI Application"]
        AUTH["Authentication & Authorization"]
        ROUTER["Intent Router"]

        subgraph PIPELINES["Processing Pipelines"]
            DATA["Data Analytics<br/>Schema Retrieval · Text-to-SQL"]
            DOC["Document Intelligence<br/>Semantic Retrieval · RAG"]
            HYBRID["Hybrid Processing<br/>Question Decomposition"]
        end

        VALIDATOR["SQL AST Validation"]
        SYNTHESIS["Answer & Insight Generation"]
    end

    subgraph SERVICES["Data & AI Services"]
        GEMINI["Google Gemini API"]
        DB[("Neon PostgreSQL")]
        EMBEDDING["Sentence Transformers"]
        FAISS[("FAISS Vector Index")]
        DOCUMENTS[("Business Documents")]
    end

    USER <--> UI
    PROXY <--> API
    API --> AUTH --> ROUTER

    ROUTER -->|DATA| DATA
    ROUTER -->|DOCUMENT| DOC
    ROUTER -->|HYBRID| HYBRID
    ROUTER -->|AMBIGUOUS| API

    DATA --> GEMINI
    DATA --> VALIDATOR
    VALIDATOR --> DB
    DB --> SYNTHESIS

    DOCUMENTS --> FAISS
    DOC --> EMBEDDING
    EMBEDDING --> FAISS
    FAISS --> DOC
    DOC --> GEMINI
    GEMINI --> SYNTHESIS

    HYBRID --> DATA
    HYBRID --> DOC

    SYNTHESIS --> GEMINI
    SYNTHESIS --> API
    API -->|SSE Streaming| PROXY
```

**Deployment:** The Next.js frontend and FastAPI backend are deployed independently on Vercel. Neon PostgreSQL provides persistent data storage, while FAISS powers semantic document retrieval.

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | Next.js 16, React 19, TypeScript, Tailwind CSS v4, Recharts, Lucide React |
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic |
| **Database** | Neon PostgreSQL (PostgreSQL 18), `psycopg2-binary`, Row-Level Security (RLS) |
| **Language Model** | Google Gemini API (`google-genai`, default model `gemini-3.5-flash-lite`) |
| **Embeddings & Vector Search** | Sentence Transformers (`all-MiniLM-L6-v2`), PyTorch (CPU-only Linux x86_64 wheels via `uv`), FAISS (`faiss-cpu`) |
| **SQL Safety & Charts** | `pglast` (PostgreSQL AST parser), Plotly |
| **Deployment** | Vercel (`datrix` frontend project + `datrix-api` FastAPI backend configuration), Neon PostgreSQL |
| **Package & Version Control** | `uv` (`pyproject.toml` + `uv.lock`), Git, GitHub |

---

## Example Questions

### Structured Data Analysis (`DATA`)
- *How many orders are present in the database?*
- *What are the monthly sales trends by order year?*
- *Show orders grouped by quarter and total revenue.*
- *Which product categories generate the highest revenue?*
- *What is the average salary by department?* (on an uploaded HR/employee CSV)

### Document Intelligence (`DOCUMENT`)
- *What is the return policy for damaged or defective items?*
- *How long does standard shipping take and what are the delivery guidelines?*
- *What are the payment and refund processing rules?*
- *Explain the seller onboarding and compliance policy.*

### Hybrid Analytics (`HYBRID`)
- *How many refunded or returned orders do we have, and under what conditions are customers eligible for a refund?*
- *Which shipping statuses show delays in our orders, and what do our shipping guidelines state about delivery timelines?*

---

## Project Structure

```text
ai-data-analyst/
│
├── app/
│   ├── main.py                  # FastAPI entrypoint, CORS, /query, /query/stream (SSE), CSV endpoints
│   ├── llm_client.py            # Centralized Gemini SDK client, error mapping, text/JSON/streaming
│   ├── intent_router.py         # Rule-based + Gemini JSON routing (DATA, DOCUMENT, HYBRID, AMBIGUOUS)
│   ├── schema_inspector.py      # Env-based Neon/PostgreSQL pool, stale recovery, transaction READ ONLY
│   ├── schema_retriever.py      # Authorized schema discovery and LLM schema formatting
│   ├── sql_templates.py         # Deterministic fast-path SQL templates for uploaded datasets
│   ├── sql_generator.py         # Date-aware Gemini SQL generation and error-guided SQL correction
│   ├── sql_validator.py         # pglast AST validation, date-cast guards, read-only enforcement
│   ├── sql_executor.py          # Read-only PostgreSQL execution with RLS session context
│   ├── data_pipeline.py         # End-to-end Text-to-SQL orchestration and retry loop
│   ├── query_pipeline.py        # Payload preparation, result analysis, Plotly charts, insights
│   ├── result_analyzer.py       # Numeric fact extraction and chart-type analysis
│   ├── chart_generator.py       # Plotly chart specification builder
│   ├── insight_generator.py     # Grounded Gemini insights with numeric hallucination guardrails
│   ├── csv_importer.py          # Two-pass streaming CSV ingestion and column-wide date inference
│   ├── datasets_store.py        # Dataset ownership metadata and authorized table resolution
│   ├── auth.py                  # Registration, scrypt hashing, JWT/cookie sessions, CSRF validation
│   ├── dashboard.py             # Dataset-aware KPI, trend, explorer, and summary endpoints
│   ├── document_loader.py       # Policy document chunking
│   ├── vector_store.py          # Lazy thread-safe SentenceTransformer loading & FAISS retrieval
│   ├── rag_answer.py            # RAG prompt construction, grounding, and streaming answers
│   ├── hybrid_decomposer.py     # Gemini JSON decomposition for hybrid questions
│   ├── hybrid_pipeline.py       # Parallel data + document branch execution
│   └── hybrid_answer.py         # Unified hybrid answer synthesis and streaming
│
├── database/
│   ├── schema.sql               # Core e-commerce relational schema
│   ├── seed.py                  # E-commerce database seed script
│   ├── setup_ingest_role.sql    # Local ingestion and read-only role setup
│   └── migrations/
│       └── 001_auth_and_datasets.sql  # app_auth schema, sessions, dataset ownership, RLS policies
│
├── documents/                   # Business policy documents (payment, return, seller, shipping)
├── vector_db/                   # Packaged FAISS index (documents.index) and chunk metadata (metadata.pkl)
├── frontend/                    # Next.js 16 + React 19 + TypeScript UI and API proxy routes
├── evaluation/                  # Intent routing test cases and evaluation scripts
├── tests/                       # Backend unit and integration test suites (unittest)
├── screenshots/                 # Application UI screenshots
│
├── pyproject.toml               # Python 3.12 project config & uv CPU-only PyTorch index for Linux
├── uv.lock                      # Cross-platform lockfile (Linux x86_64 CPU-only + macOS ARM64)
├── vercel.json                  # FastAPI Vercel deployment configuration (maxDuration & exclusions)
├── .vercelignore                # Deployment exclusions ensuring pyproject.toml + uv.lock resolution
└── README.md
```

---

## Deployment Architecture

Datrix runs as two decoupled Vercel projects backed by Neon PostgreSQL:

- **Frontend (`datrix`):** Next.js 16 application rooted in `frontend/` and live at `https://datrix-alpha.vercel.app`. All browser calls target `/api/...` Next.js server routes (`frontend/lib/proxy.ts`), keeping cookies, CSRF headers, and streaming intact while forwarding requests to the configured backend URL.
- **Backend (`datrix-api`):** FastAPI serverless deployment rooted at the repository root using `vercel.json`, `pyproject.toml`, and `uv.lock`:
  - Resolves CPU-only PyTorch wheels from `https://download.pytorch.org/whl/cpu` on Linux x86_64 to eliminate CUDA/NVIDIA/Triton bloat from the serverless bundle.
  - Packages `documents/` and `vector_db/` as read-only assets and lazily caches `all-MiniLM-L6-v2` in `/tmp/huggingface` when running on Vercel.
  - Excludes non-runtime directories (`frontend/`, `tests/`, `evaluation/`, `screenshots/`, `database/`, `.venv/`) via `.vercelignore` and `vercel.json`.
- **Database (Neon PostgreSQL 18):** Uses pooled SSL connections (`DB_SSLMODE=require`), transaction-scoped `SET TRANSACTION READ ONLY` (compatible with Neon transaction pooling), bounded connection pools (`DB_POOL_MINCONN`, `DB_POOL_MAXCONN`), stale pooled-connection recovery, and least-privilege separation between `ai_analyst_readonly` and `ai_analyst_ingest` with PostgreSQL RLS enabled on uploaded tables.

---

## Environment Variables

Configure credentials strictly in backend/Vercel environment variables and never commit `.env` files.

### Backend (`app/`)

| Variable | Purpose | Default / Notes |
|---|---|---|
| `GEMINI_API_KEY` | Google Gemini API key | **Required** for LLM calls |
| `GEMINI_MODEL` | Gemini model identifier | `gemini-3.5-flash-lite` |
| `DB_HOST` | PostgreSQL / Neon hostname | `localhost` |
| `DB_PORT` | PostgreSQL port | `5432` |
| `DB_NAME` | PostgreSQL database name | `ai_analyst` (use `neondb` on Neon) |
| `DB_READONLY_USER` | Read-only SQL execution role | `ai_analyst_readonly` |
| `DB_PASSWORD` | Password for `DB_READONLY_USER` | **Required** for SQL queries |
| `DB_INGEST_USER` | Auth & CSV ingestion role | `ai_analyst_ingest` |
| `DB_INGEST_PASSWORD` | Password for `DB_INGEST_USER` | **Required** for auth & CSV uploads |
| `DB_SSLMODE` | PostgreSQL SSL mode (`PGSSLMODE` also supported) | `require` automatically for non-local hosts |
| `DB_CONNECT_TIMEOUT` | Connection timeout in seconds | `10` |
| `DB_POOL_MINCONN` | Minimum pooled connections | `1` |
| `DB_POOL_MAXCONN` | Maximum pooled connections | `8` |
| `AUTH_SECRET_KEY` | Signing secret for auth access cookies | Required in production |
| `AUTH_ACCESS_TTL_SECONDS` | Access token lifetime in seconds | `900` |
| `AUTH_REFRESH_TTL_DAYS` | Refresh session lifetime in days | `7` |
| `ENVIRONMENT` | `development` or `production` (sets secure cookies in production) | `development` |
| `AUTH_COOKIE_SECURE` | Optional explicit cookie `Secure` flag (`true`/`false`) | Unset |
| `ALLOWED_ORIGINS` | Comma-separated CORS allowed origins | `http://localhost:3000,http://127.0.0.1:3000` |
| `HF_HOME` | Hugging Face model cache directory | `/tmp/huggingface` on Vercel, `~/.cache/huggingface` locally |
| `HF_HUB_OFFLINE` / `TRANSFORMERS_OFFLINE` | Optional offline cache enforcement (`1`/`true`) | Unset |

### Frontend (`frontend/`)

| Variable | Purpose | Default / Notes |
|---|---|---|
| `BACKEND_INTERNAL_URL` | Server-side FastAPI target URL used by Next.js API proxy | Falls back to `NEXT_PUBLIC_API_URL` |
| `NEXT_PUBLIC_API_URL` | Fallback backend URL | `http://127.0.0.1:8000` |

---

## Local Installation & Setup

### Prerequisites

- **Python 3.12** (or `uv` for locked dependency syncing)
- **Node.js and npm**
- **PostgreSQL 18** (local instance or a Neon PostgreSQL database)
- **Google Gemini API Key**

### 1. Clone the repository

```bash
git clone https://github.com/manasdeshpande06-oss/ai-data-analyst.git
cd ai-data-analyst
```

### 2. Install backend dependencies

Using `uv` (recommended for deterministic lockfile resolution):

```bash
uv sync --python 3.12
```

Or with a standard Python 3.12 virtual environment:

```bash
python3.12 -m venv .venv312
source .venv312/bin/activate
pip install -r requirements.txt
```

### 3. Configure PostgreSQL and environment variables

1. Create the `ai_analyst` database and ensure the restricted read-only role `ai_analyst_readonly` exists before running role-granting scripts (for example `CREATE ROLE ai_analyst_readonly WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;`).
2. Load the core e-commerce schema (`database/schema.sql`), then run `database/setup_ingest_role.sql` as a PostgreSQL administrator to create `ai_analyst_ingest` and the `uploaded` schema. Grant `SELECT` on `public` tables to `ai_analyst_readonly` and set passwords for both roles interactively via `\password` in `psql`.
3. Run the auth and RLS migration (`database/migrations/001_auth_and_datasets.sql`), which depends on both `ai_analyst_readonly` and `ai_analyst_ingest` already existing.
4. *(Optional)* Seed the demo e-commerce tables on a fresh database. `database/seed.py` requires `faker` (not listed in `pyproject.toml` / `requirements.txt`) and defaults `DB_CONFIG["user"]` to `manasdeshpande`, so install `faker` and update `DB_CONFIG["user"]` to a local PostgreSQL role with write permissions on `public` first:

```bash
pip install faker
python database/seed.py
```

5. Create a root `.env` file with your local database credentials, `AUTH_SECRET_KEY`, and `GEMINI_API_KEY`. Never commit `.env` files to version control.

### 4. Run the FastAPI backend

```bash
uvicorn app.main:app --reload
```

- Backend API: `http://127.0.0.1:8000`
- Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

### 5. Run the Next.js frontend

In a separate terminal:

```bash
cd frontend
npm install
npm run dev
```

- Frontend application: `http://localhost:3000`

---

## Testing & Evaluation

### Backend Test Suite (`tests/`)

The `tests/` directory contains 7 `unittest` test modules (65 total test cases) covering core application behavior and deployment safety:

| Test Module | Scope |
|---|---|
| `tests/test_gemini_migration.py` | Centralized Gemini client (`app/llm_client.py`), error mapping, and all 6 migrated LLM modules + SSE streaming |
| `tests/test_csv_upload.py` | CSV ingestion validation, size/row limits, type inference, and upload endpoints |
| `tests/test_phase4_dates_and_sql.py` | Whole-column date disambiguation, ambiguous-date safety, AST date-cast guards, and SQL/insight checks |
| `tests/test_phase5a_db_portability.py` | Environment-driven PostgreSQL config, SSL defaults, timeouts, and stale pooled connection recovery |
| `tests/test_phase5b_lazy_vector_store.py` | Thread-safe lazy `SentenceTransformer` loading, Vercel `/tmp/huggingface` cache resolution, and RAG search |
| `tests/test_phase2_deployment_readiness.py` | `vercel.json`, `pyproject.toml`, `uv.lock` Linux x86_64 CPU-only PyTorch resolution, `.vercelignore`, and `GET /` health isolation |
| `tests/test_stage2_auth_isolation.py` | `scrypt` auth, CSRF validation, user-level RLS isolation, SQL templates, and `pglast` validation |

Run the test suite with Python's `unittest` runner (database-backed integration tests require a reachable PostgreSQL instance configured in your environment):

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

### Intent Classification Evaluation (`evaluation/`)

The `evaluation/` directory includes labeled intent test sets (`test_cases.json`, `additional_test_cases.json`, `adversarial_test_cases.json`, and `unseen_test_cases.json`) along with `run_evaluation.py` and `run_unseen_evaluation.py` to evaluate routing across `DATA`, `DOCUMENT`, `HYBRID`, and `AMBIGUOUS`. Formal quantitative benchmarks for the current Gemini-backed pipeline are not reported in this repository.

---

## Application Screenshots

### Overview Dashboard

Explore dataset-specific KPIs, analytical summaries, and interactive visualizations.

![Overview Dashboard 1](<screenshots/Overview 1.png>)

![Overview Dashboard 2](<screenshots/Overview 2.png>)

### AI Analyst

Ask questions in natural language and receive grounded SQL, chart, and RAG document answers.

![AI Analyst 1](<screenshots/AI Analyst 1.png>)

![AI Analyst 2](<screenshots/Ai Analyst 2.png>)

### Data Explorer

Inspect uploaded tables, column types, and underlying sample records.

![Data Explorer](screenshots/DataExplorer.png)

### Business Insights

Discover trends, category breakdowns, and automated analytical takeaways for the active dataset.

![Business Insights](screenshots/BusinessInsights.png)

---

## Future Enhancements

- Support for additional structured file formats (Excel `.xlsx`, Parquet, and JSON).
- Per-user document uploads indexed into tenant-isolated vector namespaces alongside private CSV datasets.
- Saved query history, pinned insights, and exportable analytical reports (CSV/PDF).
- Automated end-to-end evaluation benchmarks tracking SQL execution accuracy and RAG faithfulness on the Gemini pipeline.

---

## About the Developer

**Manas Deshpande**

Computer Engineering Student | AI & Data Analytics

Focused on building practical AI systems that combine LLMs, data engineering, database security, and full-stack product architecture.

[GitHub Profile](https://github.com/manasdeshpande06-oss)
