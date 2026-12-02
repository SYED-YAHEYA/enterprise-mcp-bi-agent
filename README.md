# MCP-Connected Autonomous Data & BI Analyst Agent

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Async%20SSE-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Bounded%20ReAct-1C3C3C)
![MCP](https://img.shields.io/badge/Protocol-Model%20Context%20Protocol-blueviolet)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2%20Validated-E92063?logo=pydantic&logoColor=white)

An enterprise-grade autonomous Business Intelligence (BI) and SQL analyst built with a custom **Model Context Protocol (MCP)** tool server, **LangGraph** stateful orchestration, **PostgreSQL (`pgvector`)** hybrid retrieval, **AST-level SQL Guardrails**, and real-time **FastAPI Server-Sent Events (SSE)**.

---

## System Architecture

```text
[Browser Dashboard / API Client]
       │  POST /api/v1/analyze/stream (thread_id + natural language query)
       ▼
[FastAPI Async SSE Server] ──► [Layer 1 Guardrail: Regex Prompt Injection Firewall]
       │
       ▼
[LangGraph Bounded ReAct Agent] ◄──► [SQLite Persistent Memory Checkpoints]
       │  (Hard 5-step circuit breaker + Pydantic AnalyticsReport contract)
       ▼  MCP Protocol (stdio)
[Custom FastMCP Tool Server]
       ├── inspect_database_schema()   ──► information_schema + pgvector metadata
       ├── semantic_product_search()   ──► NumPy MiniLM + pgvector cosine similarity (<=>)
       └── execute_readonly_sql()      ──► [Layer 2 Guardrail: sqlglot AST Firewall]
                                                    │
                                                    ▼
                                       [Layer 3: PostgreSQL analyst_readonly Role]
```

---

## Live Execution Demos

### 1. Autonomous Schema Inspection & Multi-Table SQL Aggregation
The agent dynamically inspects table schemas and foreign keys before generating read-only SQL queries and streaming structured KPI cards.

![Revenue by Industry Demo](assets/01_revenue_by_industry.png)

### 2. Multi-Turn Conversational Memory (LangGraph Checkpoints)
Follow-up queries resolve against persistent SQLite thread checkpoints (`thread_id`) without requiring the user to repeat prior filters or context.

![Follow-Up Memory Demo](assets/02_followup_memory.png)

### 3. Hybrid Vector Search (`pgvector`) + Relational SQL
For conceptual queries (e.g., *"security or identity products"*), the agent invokes `semantic_product_search` using `pgvector` cosine distance (`<=>`) to resolve matching SKUs before aggregating order revenue.

![Vector Search + SQL Demo](assets/03_vector_search_sql.png)

### 4. Defense-in-Depth Prompt Injection & SQL Firewall
Adversarial jailbreaks and destructive SQL statements (`DROP`, `DELETE`, stacked queries, system catalog probes) are intercepted before reaching the LLM or database.

![Prompt Injection Guardrail Block](assets/04_guardrail_block.png)

---

## Key Engineering Highlights

* **Decoupled MCP Tool Server (`mcp_server/server.py`)**: Exposes schema discovery, semantic vector search, and SQL execution as standalone MCP tools over `stdio`, allowing the exact same data layer to plug into LangGraph, Claude Desktop, or Cursor without rewriting backend logic.
* **Three-Layer SQL Sandboxing (`agent/guardrails.py` & `db/init.sql`)**:
  1. **Input Prompt Firewall**: Blocks instruction overrides and credential exfiltration patterns before invoking the LLM.
  2. **AST Verification (`sqlglot`)**: Parses generated SQL into an Abstract Syntax Tree, enforcing a single `SELECT` statement, blocking system catalogs (`pg_shadow`, `pg_roles`), and auto-injecting `LIMIT 100`.
  3. **Database Engine Sandbox**: Executes queries under a dedicated `analyst_readonly` PostgreSQL role configured with `default_transaction_read_only = on` and a `5000ms` statement timeout.
* **Bounded Reasoning & Schema Compliance (`agent/graph.py` & `agent/schemas.py`)**: Prevents runaway tool loops via a `MAX_REASONING_STEPS = 5` circuit breaker and enforces structured JSON output via Pydantic v2 `AnalyticsReport` validation.
* **Zero-Overhead Vector Inference**: Executes `all-MiniLM-L6-v2` embeddings in pure NumPy/Safetensors inside the MCP worker, eliminating multi-gigabyte PyTorch cold-start latency.

---

## Security & Guardrails Benchmark

Automated red-team evaluation (`evals/benchmark.py`) validating prompt injection blocking, AST SQL sanitization, and automatic row-cap injection:

![Security Benchmark Output](assets/05_security_benchmark.png)

---

## Project Structure

```text
enterprise-bi-agent/
├── assets/                     # Demo screenshots & benchmark captures
├── db/
│   └── init.sql                # PostgreSQL + pgvector schema, seed data & readonly role
├── mcp_server/
│   └── server.py               # Custom FastMCP server (schema, SQL, vector search)
├── agent/
│   ├── schemas.py              # Strict Pydantic v2 AnalyticsReport contracts
│   ├── guardrails.py           # Prompt injection filter + sqlglot AST SQL firewall
│   └── graph.py                # Bounded LangGraph ReAct workflow + SQLite checkpointer
├── api/
│   └── main.py                 # Async FastAPI SSE streaming server
├── evals/
│   └── benchmark.py            # Automated adversarial & SQL compliance test suite
├── docker-compose.yml          # PostgreSQL 16 (pgvector) container configuration
├── seed_embeddings.py          # One-time vector embedding generator for products
├── index.html                  # Real-time SSE trace & KPI dashboard
├── .env.example                # Environment variable template
└── requirements.txt            # Python dependencies
```

---

## Local Setup & Quickstart

### 1. Start PostgreSQL with `pgvector`
```bash
docker compose up -d
```

### 2. Create Virtual Environment & Install Dependencies
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configure Environment Variables
```bash
cp .env.example .env
# Open .env and add your GOOGLE_API_KEY from Google AI Studio
```

### 4. Seed `pgvector` Embeddings & Run Security Evals
```bash
python seed_embeddings.py
python evals/benchmark.py
```

### 5. Launch the FastAPI + MCP Server
```bash
uvicorn api.main:app --reload --port 8000
```
Open **`http://localhost:8000`** in your browser to interact with the live dashboard.