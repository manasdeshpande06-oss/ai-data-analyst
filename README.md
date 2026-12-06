# Datrix
### AI-Powered Data Analytics Platform — From Natural Language to Actionable Data Insights

An AI-powered analytics platform that transforms natural-language questions into SQL queries, retrieves answers from business documents, and generates dataset-aware dashboards.

**AI | LLMs | Text-to-SQL | RAG | PostgreSQL | FastAPI | Next.js**

[GitHub Repository](https://github.com/manasdeshpande06-oss/ai-data-analyst)

---

## Project Overview

Traditional data analysis often requires users to understand SQL, database schemas, and multiple reporting tools before they can extract useful insights.

**Datrix bridges this gap.**

It provides a conversational analytics interface where users can upload datasets, ask questions in plain English, explore automatically generated dashboards, and retrieve information from business documents.

The platform combines **Large Language Models (LLMs), Retrieval-Augmented Generation (RAG), semantic search, and dynamic SQL generation** into a unified analytics workflow.

Rather than relying on a fixed dataset or predefined queries, the system can discover uploaded database tables and adapt its analysis to the selected dataset.

## Key Capabilities

### 1. Natural Language to SQL
- Converts user questions into SQL queries using Llama 3.2.
- Retrieves relevant database schema information before query generation.
- Validates generated SQL and database references before execution.
- Executes queries against PostgreSQL and presents structured results.

### 2. Dynamic Dataset Analysis
- Upload CSV files and ingest them into PostgreSQL.
- Automatically discover uploaded tables and their schemas.
- Switch between the original e-commerce database and uploaded datasets.
- Generate dataset-specific KPIs, trends, breakdowns, and insights.
- Scope analytical queries to the currently selected dataset.

### 3. Retrieval-Augmented Generation (RAG)
- Processes business policy documents for semantic retrieval.
- Generates embeddings using Sentence Transformers.
- Uses FAISS for vector similarity search.
- Retrieves relevant document context to answer questions.
- Supports document-based questions alongside structured data analysis.

### 4. Intelligent Query Routing
The intent router classifies incoming questions into four categories:

| Intent | Purpose |
|---|---|
| DATA | Structured database analysis |
| DOCUMENT | Business document retrieval |
| HYBRID | Combines structured data and document context |
| AMBIGUOUS | Identifies questions requiring clarification |

### 5. Interactive Analytics Dashboard
- Dataset-aware KPI cards and visualisations.
- Trend and category-level analysis.
- Business insights and column statistics.
- Sample records and data exploration.
- Dashboard updates when the active dataset changes.

---

## How It Works

```mermaid
flowchart TD
    A[User Question] --> B[Next.js Frontend]
    B --> C[FastAPI Backend]
    C --> D[Intent Classification]

    D -->|DATA| E[Schema Retrieval]
    E --> F[LLM SQL Generation]
    F --> G[SQL Validation]
    G --> H[PostgreSQL]
    H --> I[Query Results and Insights]

    D -->|DOCUMENT| J[Document Embeddings]
    J --> K[FAISS Vector Search]
    K --> L[RAG Response]

    D -->|HYBRID| E
    D -->|HYBRID| K

    I --> M[Interactive Dashboard]
    L --> N[Conversational Response]
```

### Analytical Workflow

1. The user submits a natural-language question.
2. The intent router identifies the appropriate processing pipeline.
3. For data questions, the schema retriever identifies relevant tables and columns.
4. Llama 3.2 generates an SQL query using the retrieved schema context.
5. The generated query undergoes validation before database execution.
6. PostgreSQL returns the results, which are presented through the application.
7. For document questions, FAISS retrieves relevant content and the RAG pipeline generates a contextual response.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | Next.js, React, TypeScript |
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| Language Model | Llama 3.2, Ollama |
| Embedding Model | Sentence Transformers |
| Vector Database / Search | FAISS |
| Data Analysis | Python, SQL |
| Visualisation | Recharts |
| Version Control | Git, GitHub |

---

## Example Questions

The platform supports natural-language analytical questions such as:

**Structured Data Analysis**
- How many orders are present in the database?
- What is the average salary by department?
- Which categories generate the highest revenue?
- Show the monthly trend for the selected dataset.

**Document Intelligence**
- What is the return policy?
- What are the shipping guidelines?
- Explain the seller policy.

**Dynamic Dataset Analysis**
- Upload an employee or sales CSV.
- Select the uploaded dataset.
- Ask questions about its columns and records.
- Explore automatically generated KPIs and visualisations.

---

## Project Structure

```text
ai-data-analyst/
│
├── app/
│   ├── main.py
│   ├── dashboard.py
│   ├── data_pipeline.py
│   ├── intent_router.py
│   ├── query_pipeline.py
│   ├── schema_retriever.py
│   ├── sql_generator.py
│   └── rag_answer.py
│
├── database/
├── frontend/
├── uploads/
├── vector_db/
│
├── requirements.txt
├── requirements-lock.txt
└── README.md
```

---

## Getting Started

### Prerequisites

- Python 3.12
- Node.js and npm
- PostgreSQL
- Ollama

### 1. Clone the repository

```bash
git clone https://github.com/manasdeshpande06-oss/ai-data-analyst.git
cd ai-data-analyst
```

### 2. Set up the Python environment

```bash
python3.12 -m venv .venv312
source .venv312/bin/activate
pip install -r requirements.txt
```

### 3. Configure the database and environment

- Set up PostgreSQL.
- Configure the database connection using the environment variables expected by the backend.
- Configure the frontend environment variables.
- Set up the database schema and required application data.

Keep credentials and environment files private. Never commit secrets to GitHub.

### 4. Set up the language model

Install Ollama and download the model:

```bash
ollama pull llama3.2
```

Ensure Ollama is running before starting the application.

### 5. Run the backend

From the project root:

```bash
uvicorn app.main:app --reload
```

Backend: `http://127.0.0.1:8000`

API documentation: `http://127.0.0.1:8000/docs`

### 6. Run the frontend

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

Frontend: `http://localhost:3000`

---

## Engineering Highlights

This project focuses on more than generating responses from an LLM. It brings together several components required for a practical AI-powered analytics application:

- **Schema-aware SQL generation:** Uses database structure to guide query generation.
- **Dataset isolation:** Supports dataset-scoped analysis instead of blindly querying unrelated tables.
- **Hybrid information retrieval:** Handles both structured database queries and unstructured business documents.
- **Dynamic dashboard generation:** Adapts analytical summaries and visualisations to the active dataset.
- **Modular backend architecture:** Separates intent routing, schema retrieval, SQL generation, query execution, and document retrieval.

---
## Testing & Evaluation

### Software Testing

The application has undergone backend and integration testing across its core analytical workflows.

| Component | Validation |
|---|---|
| Backend test suite | 16/16 tests passed |
| Text-to-SQL | SQL generation, validation and execution verified |
| Dataset selection | Dataset-scoped query execution verified |
| CSV ingestion | Uploaded table discovery and analysis verified |
| Dashboard APIs | Dataset-specific KPI and analytics endpoints verified |
| RAG pipeline | Business policy document retrieval verified |
| Frontend | Core dashboard and dataset-switching workflows manually verified |

### AI Evaluation Framework

The system's AI components can be evaluated across the following dimensions:

- **SQL Correctness:** Compare generated query results against expected database results.
- **Schema Retrieval:** Assess whether relevant tables and columns are retrieved for a question.
- **RAG Relevance:** Evaluate the relevance of retrieved document chunks.
- **Answer Faithfulness:** Verify that generated responses are grounded in retrieved context or query results.
- **Intent Classification:** Evaluate routing performance across DATA, DOCUMENT, HYBRID and AMBIGUOUS categories.

Formal quantitative AI evaluation benchmarks are not currently reported.

## Future Enhancements

- Cloud deployment with a publicly accessible demo.
- Support for additional data formats.
- Advanced analytical and predictive capabilities.
- Improved SQL explanations and query transparency.

---
## Application Screenshots

### Overview Dashboard

Explore dataset-specific KPIs, analytical summaries, and interactive visualisations.

![Overview Dashboard 1](<screenshots/Overview 1.png>)

![Overview Dashboard 2](<screenshots/Overview 2.png>)

### AI Analyst

Ask questions in natural language and receive data-driven answers through the Text-to-SQL and RAG pipelines.

![AI Analyst 1](<screenshots/AI Analyst 1.png>)

![AI Analyst 2](<screenshots/Ai Analyst 2.png>)

### Data Explorer

Explore uploaded datasets and interact with their underlying data.

![Data Explorer](screenshots/DataExplorer.png)

### Business Insights

Discover trends, patterns, and analytical insights from your selected dataset.

![Business Insights](screenshots/BusinessInsights.png)

## About the Developer

**Manas Deshpande**

Computer Engineering Student | AI & Data Analytics

Interested in building practical AI applications that combine LLMs, data engineering, and intelligent analytics.

[GitHub Profile](https://github.com/manasdeshpande06-oss)
