# Datrix

### AI-Powered Data Analytics Platform | Natural Language to Actionable Insights

**Datrix** is an AI-powered data analytics platform that transforms natural-language questions into actionable business insights by combining structured data analysis, document intelligence, and interactive visualizations.

The platform integrates **Large Language Models (LLMs), Text-to-SQL, Retrieval-Augmented Generation (RAG), semantic search, and PostgreSQL** into a unified conversational analytics experience.

Users can upload CSV datasets, ask questions about their data, retrieve information from business documents, and explore dataset-aware dashboards without manually writing SQL queries.

**Live Application:** https://datrix-alpha.vercel.app

**Backend API:** https://datrix-api.vercel.app

**Repository:** https://github.com/manasdeshpande06-oss/ai-data-analyst

---

## 1. Project Overview

Traditional business analytics often requires users to understand database schemas, write SQL queries, and navigate separate reporting tools.

Datrix simplifies this process through an AI-driven analytical workflow.

Users interact with their data through natural language. The application identifies the intent behind each question, retrieves relevant context, and routes the request through the appropriate processing pipeline.

The platform supports three primary analytical capabilities:

- **Structured Data Analysis:** Converts natural-language questions into SQL queries and executes them against PostgreSQL.
- **Document Intelligence:** Retrieves relevant information from business documents using semantic search and RAG.
- **Hybrid Analysis:** Combines structured database results with relevant document context to answer questions requiring multiple information sources.

Datrix also supports CSV ingestion, user-specific dataset management, interactive dashboards, and automated business insights.

## 2. Key Features

### 2.1 Natural Language to SQL

Enables users to perform database analysis through conversational queries.

- Converts natural-language questions into SQL using Gemini.
- Retrieves relevant database schema information to provide context for query generation.
- Validates generated SQL before execution.
- Executes analytical queries against PostgreSQL.
- Processes query results and generates contextual analytical summaries.
- Supports questions involving aggregations, filtering, grouping, and business metrics.

### 2.2 Dynamic Dataset Analysis

Supports analysis of user-uploaded CSV datasets.

- Upload CSV files and ingest their contents into PostgreSQL.
- Automatically inspect uploaded table structures.
- Infer column data types during ingestion.
- Discover and select available datasets.
- Perform dataset-specific analytical queries.
- Generate KPIs, summaries, trends, and visualizations based on the active dataset.
- Maintain user-specific dataset ownership and access isolation.

### 2.3 Retrieval-Augmented Generation (RAG)

Enables question answering over business documents.

- Loads business policy documents into the document-processing pipeline.
- Splits documents into smaller chunks for retrieval.
- Generates semantic embeddings using Sentence Transformers.
- Uses FAISS for vector similarity search.
- Retrieves relevant document context for incoming questions.
- Generates context-aware responses grounded in retrieved information.

### 2.4 Intelligent Query Routing

Datrix implements an intent-routing layer that classifies incoming questions into four categories.

| Intent | Processing Strategy |
|---|---|
| DATA | Structured database analysis |
| DOCUMENT | Document retrieval and question answering |
| HYBRID | Combines database analysis and document retrieval |
| AMBIGUOUS | Identifies questions requiring clarification |

The routing layer determines which analytical pipeline should process a request, avoiding unnecessary execution of unrelated workflows.

### 2.5 Interactive Analytics Dashboard

Provides dataset-aware analytical visualizations.

- Dataset-specific KPI cards.
- Interactive charts and visualizations.
- Revenue, sales, and business performance analysis.
- Trend and category-level analysis.
- Business insights and column statistics.
- Sample records and data exploration.
- Dashboard updates based on the active dataset.

### 2.6 Application Security

Implements authentication and database-level access controls.

- User authentication and session management.
- CSRF protection for authenticated operations.
- PostgreSQL Row-Level Security (RLS).
- User-specific dataset ownership and access checks.
- Separate database roles for ingestion and read-only analytical operations.

## 3. System Architecture

Datrix follows a modular architecture separating frontend interaction, backend orchestration, structured data processing, and document retrieval.

### High-Level Architecture

```mermaid
flowchart TD
    U[User] --> FE[Next.js Frontend]
    FE --> API[FastAPI Backend]

    API --> AUTH[Authentication and Access Control]
    API --> IR[Intent Router]

    IR -->|DATA| SCHEMA[Schema Retriever]
    SCHEMA --> LLM[Gemini]
    LLM --> VALIDATOR[SQL Validation]
    VALIDATOR --> DB[(Neon PostgreSQL)]
    DB --> RESULT[Result Analyzer]

    IR -->|DOCUMENT| DOC[Document Processing]
    DOC --> EMBED[Sentence Transformers]
    EMBED --> FAISS[FAISS Vector Search]
    FAISS --> RAG[RAG Answer Generation]

    IR -->|HYBRID| SCHEMA
    IR -->|HYBRID| FAISS

    RESULT --> RESPONSE[Analytical Response]
    RAG --> RESPONSE
    RESPONSE --> FE

    DB --> DASH[Dashboard Data Services]
    DASH --> FE
```

### Component Responsibilities

| Component | Responsibility |
|---|---|
| Next.js Frontend | User interface, authentication flows, analytics dashboards, and API communication |
| FastAPI Backend | API endpoints, request orchestration, and analytical processing |
| Intent Router | Classifies questions into DATA, DOCUMENT, HYBRID, or AMBIGUOUS |
| Schema Retriever | Identifies relevant database tables and columns |
| Gemini | Natural-language understanding, SQL generation, and response generation |
| SQL Validator | Validates generated SQL before execution |
| PostgreSQL | Stores application data and uploaded datasets |
| Sentence Transformers | Generates semantic embeddings |
| FAISS | Performs vector similarity search |
| RAG Pipeline | Generates document-grounded responses |
| Result Analyzer | Processes query results into analytical summaries |
| Dashboard Services | Retrieves dataset-aware KPIs, statistics, and chart data |

### Analytical Request Lifecycle

1. The user submits a natural-language question through the Next.js frontend.
2. The FastAPI backend receives and processes the request.
3. The intent router determines the appropriate analytical workflow.
4. For structured questions, the schema retriever identifies relevant database tables and columns.
5. Gemini generates an SQL query using the retrieved schema context.
6. The SQL validation layer checks the generated query before execution.
7. PostgreSQL executes the validated query and returns structured results.
8. Result-analysis components process the returned data and generate analytical summaries.
9. For document questions, the RAG pipeline retrieves relevant document chunks through FAISS.
10. For hybrid questions, structured results and retrieved document context are combined.
11. The frontend presents the resulting information to the user.

## 4. Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript |
| Backend | Python 3.12, FastAPI |
| Database | PostgreSQL, Neon |
| LLM Integration | Google Gemini API |
| Embeddings | Sentence Transformers |
| Vector Database | FAISS |
| Data Processing | Python, Pandas, SQL |
| SQL Validation | pglast |
| Visualization | Recharts, Plotly |
| API Communication | REST, Server-Sent Events |
| Authentication | Session-based authentication, CSRF protection |
| Database Security | PostgreSQL Row-Level Security |
| Deployment | Vercel |
| Version Control | Git, GitHub |

## 5. Example Use Cases

### Structured Data Analysis

- How many orders are present in the database?
- Which categories generate the highest revenue?
- Calculate total sales and profit by region.
- Show monthly performance trends.
- Which products have the highest sales?

### Document Intelligence

- What is the return policy?
- What are the shipping guidelines?
- Explain the seller policy.
- What does the payment policy specify?

### Hybrid Analysis

- Compare sales performance with the relevant business policies.
- Analyze structured business data alongside supporting document information.

### Uploaded Dataset Analysis

- Upload an employee, sales, or other CSV dataset.
- Select the uploaded dataset.
- Ask questions about its columns and records.
- Explore analytical summaries and visualizations generated from the dataset.

## 6. Database and Data Management

Datrix uses PostgreSQL as its primary relational database.

The application supports both application-managed data and dynamically uploaded datasets.

### Dataset Management

- CSV ingestion into PostgreSQL.
- Dynamic table and schema inspection.
- Column data-type inference.
- Dataset discovery and selection.
- User-specific dataset ownership.
- Dataset-aware analytical queries.

### Database Access Control

The database architecture uses separate roles for different operations:

| Database Role | Responsibility |
|---|---|
| `ai_analyst_ingest` | Dataset ingestion and permitted write operations |
| `ai_analyst_readonly` | Read-only analytical query execution |

PostgreSQL Row-Level Security provides an additional layer of isolation for user-uploaded datasets.

## 7. Project Structure

```text
ai-data-analyst/
│
├── app/
│   ├── main.py
│   ├── auth.py
│   ├── csv_importer.py
│   ├── datasets_store.py
│   ├── dashboard.py
│   ├── data_pipeline.py
│   ├── intent_router.py
│   ├── query_pipeline.py
│   ├── schema_inspector.py
│   ├── schema_retriever.py
│   ├── sql_generator.py
│   ├── sql_templates.py
│   ├── sql_validator.py
│   ├── sql_executor.py
│   ├── result_analyzer.py
│   ├── insight_generator.py
│   ├── document_loader.py
│   ├── vector_store.py
│   ├── rag_answer.py
│   ├── hybrid_pipeline.py
│   └── evaluation/
│
├── database/
│   └── migrations/
│
├── documents/
│   ├── payment_policy.txt
│   ├── return_policy.txt
│   ├── seller_policy.txt
│   └── shipping_policy.txt
│
├── evaluation/
├── frontend/
├── screenshots/
├── tests/
├── vector_db/
│
├── pyproject.toml
├── uv.lock
├── requirements.txt
├── requirements-lock.txt
├── RUN_INSTRUCTIONS.md
└── README.md
```

## 8. Local Development Setup

### Prerequisites

- Python 3.12
- Node.js and npm
- PostgreSQL database
- Google Gemini API key

### Clone the Repository

```bash
git clone https://github.com/manasdeshpande06-oss/ai-data-analyst.git

cd ai-data-analyst
```

### Set Up the Python Environment

```bash
python3.12 -m venv .venv312

source .venv312/bin/activate

pip install -r requirements.txt
```

### Configure the Backend

Configure the required environment variables for:

- PostgreSQL connection details.
- Database ingestion and read-only credentials.
- Google Gemini API authentication.
- Application authentication secrets.
- Environment-specific settings.

The application uses environment variables rather than hardcoded credentials.

### Configure PostgreSQL

1. Create or configure a PostgreSQL database.
2. Apply the required database schema and migrations.
3. Configure the application database roles and permissions.
4. Enable the required Row-Level Security policies.
5. Configure the backend database connection settings.

Refer to `RUN_INSTRUCTIONS.md` and the database migration files for the project-specific setup procedure.

### Configure the Frontend

Open another terminal:

```bash
cd frontend

npm install
```

Configure the frontend API connection to point to the local FastAPI backend.

### Start the Backend

From the project root:

```bash
uvicorn app.main:app --reload
```

Backend:

`http://127.0.0.1:8000`

API documentation:

`http://127.0.0.1:8000/docs`

### Start the Frontend

From the `frontend` directory:

```bash
npm run dev
```

Frontend:

`http://localhost:3000`

**Configuration note:** Set the required backend and frontend environment variables before starting the application. Never commit actual credentials, API keys, passwords, or secret environment files.

## 9. Testing and Evaluation

Datrix includes automated testing infrastructure for backend functionality, database operations, authentication, data ingestion, and production reliability.

### Software Testing

The test suite covers:

- Backend API functionality.
- CSV ingestion and validation.
- Authentication and session handling.
- User-level dataset isolation.
- SQL generation and validation.
- Query-processing workflows.
- Dashboard data processing.
- Hybrid analytical workflows.
- Production error handling.
- Deployment configuration checks.

Run the backend test suite using:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

### AI Evaluation Infrastructure

The repository also includes an SQL evaluation framework with test cases, reference results, and evaluation scripts.

| Evaluation Area | Objective |
|---|---|
| SQL Correctness | Compare generated query results against expected results |
| Schema Retrieval | Assess retrieval of relevant tables and columns |
| Intent Classification | Evaluate DATA, DOCUMENT, HYBRID, and AMBIGUOUS routing |
| RAG Retrieval | Assess relevance of retrieved document chunks |
| Answer Grounding | Check whether responses are supported by retrieved context or query results |

The evaluation infrastructure supports systematic testing of analytical workflows. Formal quantitative AI accuracy benchmarks are not claimed in this README.

## 10. Deployment Architecture

Datrix uses a split cloud deployment architecture.

### Frontend

- Framework: Next.js.
- Hosting: Vercel.
- Project Root Directory: `frontend/`.
- Application: https://datrix-alpha.vercel.app

### Backend

- Framework: FastAPI.
- Hosting: Vercel.
- Application: https://datrix-api.vercel.app
- API documentation: https://datrix-api.vercel.app/docs

### Database

- Database: PostgreSQL.
- Hosting: Neon.
- Connection: Secure PostgreSQL connections with the configured database roles and permissions.

### AI and Retrieval Services

- LLM integration through the Google Gemini API.
- Semantic embeddings through Sentence Transformers.
- Vector similarity search through FAISS.

The frontend communicates with the backend through the configured API proxy. The backend handles authentication, query processing, database access, document retrieval, and analytical response generation.

### Deployment Overview

```mermaid
flowchart TD
    USER[User Browser]

    subgraph VERCEL_FRONTEND["Vercel - Frontend"]
        NEXT[Next.js Application]
        PROXY[API Proxy]
        NEXT --> PROXY
    end

    subgraph VERCEL_BACKEND["Vercel - Backend"]
        FASTAPI[FastAPI Application]
        AUTH[Authentication]
        ROUTER[Query Processing]
        FASTAPI --> AUTH
        FASTAPI --> ROUTER
    end

    subgraph EXTERNAL["External Services"]
        NEON[(Neon PostgreSQL)]
        GEMINI[Google Gemini API]
        VECTOR[FAISS Vector Search]
        EMBED[Sentence Transformers]
    end

    USER --> NEXT
    PROXY --> FASTAPI

    ROUTER --> NEON
    ROUTER --> GEMINI
    ROUTER --> EMBED
    EMBED --> VECTOR
    VECTOR --> ROUTER
```

## 11. Engineering Challenges and Technical Decisions

Key engineering areas explored during the development of Datrix include:

**Schema-Aware Text-to-SQL**

Designing a query-generation pipeline that retrieves relevant database schema context before generating SQL, followed by SQL validation and controlled execution.

**Multi-Path AI Orchestration**

Separating structured data analysis, document retrieval, and hybrid workflows through an intent-routing layer.

**Retrieval-Augmented Generation**

Implementing document chunking, semantic embeddings, vector similarity search, and context-grounded answer generation.

**Dynamic Data Ingestion**

Handling user-uploaded CSV files, schema inspection, data-type inference, and dynamic PostgreSQL table management.

**Database Security**

Implementing authentication, separate database roles, and PostgreSQL Row-Level Security to support user-level dataset isolation.

**Production Deployment**

Deploying a separate Next.js frontend and FastAPI backend, configuring Vercel build environments, and integrating Neon PostgreSQL with production database connections.

**Production Reliability**

Improving database connection handling, transient error recovery, LLM request retries, dashboard query efficiency, API error handling, and chart rendering reliability.

## 12. Current Limitations and Future Improvements

Potential areas for continued development include:

- Improving SQL generation accuracy for complex analytical questions.
- Expanding quantitative Text-to-SQL and RAG evaluation.
- Strengthening metric-aware business insight generation.
- Supporting larger CSV uploads through scalable ingestion workflows.
- Improving analytical handling of complex date formats.
- Adding usage analytics and query-performance monitoring.
- Expanding document formats and retrieval capabilities.
- Further optimizing cold-start behavior and production response times.

These are areas for future development, not features claimed as already completed.

## 13. Application Screenshots

### Overview Dashboard

Dataset-specific KPIs, summaries, and interactive visualizations.

![Overview Dashboard 1](screenshots/Overview%201.png)

![Overview Dashboard 2](screenshots/Overview%202.png)

### AI Analyst

Natural-language interaction with the Text-to-SQL and document retrieval pipelines.

![AI Analyst 1](screenshots/AI%20Analyst%201.png)

![AI Analyst 2](screenshots/Ai%20Analyst%202.png)

### Data Explorer

Explore uploaded datasets and their underlying records.

![Data Explorer](screenshots/DataExplorer.png)

### Business Insights

Explore analytical summaries and business insights.

![Business Insights](screenshots/BusinessInsights.png)

---

## 14. About

**Manas Deshpande**

Computer Engineering Student | AI & Data Analytics

Interested in developing practical AI applications involving Large Language Models, Retrieval-Augmented Generation, data engineering, and intelligent analytics.

**GitHub:** https://github.com/manasdeshpande06-oss

**Live Project:** https://datrix-alpha.vercel.app

---

*Datrix — From Natural Language to Actionable Data Insights.*
