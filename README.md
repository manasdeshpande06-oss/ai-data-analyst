# Datrix

### AI-Powered Data Analytics Platform | Natural Language to Actionable Insights

Datrix is an AI-powered data analytics platform that enables users to explore structured datasets and business documents through natural-language conversations.

It combines **Large Language Models (LLMs), Text-to-SQL, Retrieval-Augmented Generation (RAG), semantic search, and interactive analytics** to make data analysis more accessible without requiring users to write SQL manually.

Users can upload CSV datasets, ask analytical questions, retrieve information from business documents, and explore dataset-aware dashboards through a unified interface.

**Tech Stack:** Python · FastAPI · PostgreSQL · Llama 3.2 · Ollama · FAISS · Sentence Transformers · Next.js · React · TypeScript

https://datrix-alpha.vercel.app

---

## 1. Project Overview

Traditional data analysis often requires knowledge of SQL, database schemas, and separate reporting tools.

Datrix addresses this problem through a conversational analytics workflow.

Instead of manually writing database queries or searching through business documents, users can ask questions in natural language. The application identifies the type of question, retrieves the relevant context, and executes the appropriate analytical workflow.

The platform supports three primary information-processing capabilities:

- **Structured data analysis:** Natural-language questions converted into SQL queries.
- **Document intelligence:** Semantic retrieval and question answering over business documents.
- **Hybrid analysis:** Combines structured data and document context to answer questions requiring both sources.

The application also supports uploaded datasets, user-specific dataset management, and interactive analytical dashboards.

## 2. Key Features

### Natural Language to SQL

- Converts natural-language questions into SQL using Llama 3.2.
- Retrieves relevant database schema information to provide context for SQL generation.
- Validates generated SQL before execution.
- Executes analytical queries against PostgreSQL.
- Presents query results and analytical summaries through the interface.

### Dynamic Dataset Analysis

- Upload CSV files and ingest their contents into PostgreSQL.
- Automatically inspect uploaded table structures.
- Discover and select available datasets.
- Perform dataset-specific analytical queries.
- Generate KPIs, summaries, trends, and visualisations based on available data.

### Retrieval-Augmented Generation (RAG)

- Loads business policy documents into the document-processing pipeline.
- Splits documents into smaller chunks for retrieval.
- Generates vector embeddings using Sentence Transformers.
- Uses FAISS for semantic similarity search.
- Retrieves relevant document context for question answering.
- Grounds document-based responses in retrieved information.

### Intelligent Query Routing

Datrix includes an intent-routing layer that classifies incoming questions into four categories.

| Intent | Purpose |
|---|---|
| DATA | Structured database analysis |
| DOCUMENT | Business document retrieval |
| HYBRID | Combines structured data and document context |
| AMBIGUOUS | Identifies questions requiring clarification |

This routing layer determines which processing pipeline should handle a user's question.

### Interactive Analytics Dashboard

- Dataset-aware KPI cards.
- Interactive charts and visualisations.
- Trend and category-level analysis.
- Business insights and column statistics.
- Sample records and data exploration.
- Dashboard updates when the active dataset changes.

### Application Security

- User authentication and session management.
- CSRF protection for authenticated operations.
- PostgreSQL Row-Level Security for dataset isolation.
- User-specific dataset ownership and access checks.

## 3. System Architecture

Datrix uses a modular architecture that separates frontend interaction, backend processing, structured data analysis, and document retrieval.

```mermaid
flowchart TD
    A[User] --> B[Next.js Frontend]
    B --> C[FastAPI Backend]
    C --> D[Intent Router]

    D -->|DATA| E[Schema Retriever]
    E --> F[Llama 3.2]
    F --> G[SQL Validator]
    G --> H[PostgreSQL]
    H --> I[Result Analyzer]

    D -->|DOCUMENT| J[Document Processing]
    J --> K[Sentence Transformers]
    K --> L[FAISS Search]
    L --> M[RAG Answer Generation]

    D -->|HYBRID| E
    D -->|HYBRID| L

    I --> N[Analytical Response]
    M --> N
    N --> B
```

### Analytical Request Lifecycle

1. The user submits a natural-language question through the frontend.
2. The FastAPI backend receives the request.
3. The intent router determines whether the request requires structured data, document retrieval, or both.
4. For structured questions, the schema retriever identifies relevant tables and columns.
5. The LLM generates an SQL query using the retrieved schema context.
6. The SQL validation layer checks the generated query before execution.
7. PostgreSQL executes the query and returns structured results.
8. The result-analysis components generate analytical summaries and insights.
9. For document questions, FAISS retrieves relevant document chunks and the RAG pipeline generates a contextual response.
10. The frontend presents the resulting information.

## 4. Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | Next.js, React, TypeScript |
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| LLM | Llama 3.2 |
| Model Runtime | Ollama |
| Embeddings | Sentence Transformers |
| Vector Search | FAISS |
| Data Processing | Python, SQL |
| Visualisation | Recharts |
| API Communication | REST, Server-Sent Events |
| Version Control | Git, GitHub |

## 5. Example Use Cases

**Structured Data Analysis**

- How many orders are present in the database?
- Which categories generate the highest revenue?
- Calculate total sales and profit by region.
- Show monthly performance trends.
- Which products have the highest sales?

**Document Intelligence**

- What is the return policy?
- What are the shipping guidelines?
- Explain the seller policy.
- What does the payment policy specify?

**Hybrid Analysis**

- Compare sales performance with the relevant business policies.
- Analyse structured business data alongside supporting document information.

**Uploaded Dataset Analysis**

- Upload an employee, sales, or other CSV dataset.
- Select the uploaded dataset.
- Ask questions about its columns and records.
- Explore the resulting analytical summaries and visualisations.

## 6. Project Structure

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
├── requirements.txt
├── requirements-lock.txt
├── RUN_INSTRUCTIONS.md
└── README.md
```

## 7. Getting Started

### Prerequisites

- Python 3.12
- Node.js and npm
- PostgreSQL
- Ollama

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

### Configure PostgreSQL

1. Install and start PostgreSQL.
2. Create the application database.
3. Configure the backend environment variables.
4. Apply the required database schema and migrations.
5. Configure the required database roles and permissions.

Refer to `RUN_INSTRUCTIONS.md` for the project's setup details.

### Configure Ollama

Install Ollama and download the required model:

```bash
ollama pull llama3.2
```

Ensure Ollama is running before starting the backend.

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

Open another terminal:

```bash
cd frontend

npm install

npm run dev
```

Frontend:

`http://localhost:3000`

**Configuration note:** Configure the required environment variables for the backend and frontend before starting the application. Never commit actual credentials, API keys, or secret environment files.

## 8. Testing and Evaluation

Datrix includes testing and evaluation infrastructure for its backend and AI-powered analytical workflows.

### Software Testing

The project includes tests covering:

- Backend functionality.
- CSV ingestion and validation.
- Authentication and user-level dataset isolation.
- Dataset management and analytical workflows.

The backend test suite previously recorded 16 passing tests. Test results should be re-run against the current version before being treated as a current release metric.

### AI Evaluation Infrastructure

The repository includes an SQL evaluation framework with test cases, reference results, and evaluation scripts.

Relevant evaluation areas include:

| Evaluation Area | Objective |
|---|---|
| SQL Correctness | Compare generated query results against expected results |
| Schema Retrieval | Assess retrieval of relevant tables and columns |
| Intent Classification | Evaluate DATA, DOCUMENT, HYBRID and AMBIGUOUS routing |
| RAG Retrieval | Assess relevance of retrieved document chunks |
| Answer Grounding | Check whether responses are supported by retrieved context or query results |

Formal quantitative AI evaluation results are not currently reported as a verified benchmark.

## 9. Deployment Architecture

The current application uses a split deployment architecture:

- **Frontend:** Next.js application deployed on Vercel.
- **Backend:** FastAPI running on the developer's local machine.
- **Public backend connectivity:** ngrok HTTPS tunnel.
- **Database and LLM runtime:** PostgreSQL and Ollama running in the local development environment.

The frontend communicates with the backend through the configured API proxy.

**Deployment limitation:** The backend currently depends on the developer's machine being online, with FastAPI and ngrok running. This is a demonstration deployment rather than an independently hosted, always-available production backend.

## 10. Engineering Challenges and Learning

Key engineering areas explored during development include:

- Designing a schema-aware Text-to-SQL pipeline.
- Separating structured database queries from unstructured document retrieval.
- Building an intent router for multiple AI processing paths.
- Managing dynamically uploaded datasets in PostgreSQL.
- Implementing user-level database isolation.
- Validating LLM-generated SQL before execution.
- Integrating a local LLM runtime with a web application.
- Connecting a deployed frontend to a locally hosted backend.

## 11. Current Limitations and Future Improvements

Current areas for improvement include:

- Improving SQL generation accuracy for complex analytical questions.
- Strengthening metric-aware business insight generation.
- Improving date-format detection and analytical handling.
- Expanding quantitative RAG and Text-to-SQL evaluation.
- Supporting larger CSV uploads.
- Moving the backend and model runtime to persistent cloud infrastructure.

These are ongoing engineering improvements rather than features claimed as already completed.

## 12. Application Screenshots

### Overview Dashboard

Dataset-specific KPIs, summaries, and interactive visualisations.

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

Explore analytical summaries and insights.

![Business Insights](screenshots/BusinessInsights.png)

---

## About

**Manas Deshpande**

Computer Engineering Student | AI & Data Analytics

Interested in building practical AI applications involving LLMs, retrieval systems, data engineering, and intelligent analytics.

[GitHub Profile](https://github.com/manasdeshpande06-oss)
