# DataLens AI — Complete Repository, Functionality, Architecture & UI/UX Audit Report

**Audit Mode:** Read-Only Static Code & Schema Inspection (No live execution, no DB writes, no API calls, no code modifications).  
**Repository:** `https://github.com/nandakumar-123/DataLens-AI` (local workspace: `c:\Users\Soundar\Documents\Ai_Data_Analiser`)

---

## 1. Executive Summary

DataLens AI is a full-stack, multi-agent tabular data analysis platform built with a **Next.js (React 19, TypeScript, Tailwind CSS)** frontend and a **FastAPI (Python, SQLAlchemy, SQLite)** backend. It guides users through an 8-stage analytical pipeline:
1. **Agent 1:** Ingestion, profiling & multi-dataset combination
2. **Agent 2:** Data quality diagnosis & cleaning recommendations
3. **Agent 3:** Cleaning validation & dataset export
4. **Agent 4:** Exploratory Data Analysis (EDA), statistics & natural-language Q&A
5. **Agent 5:** Correlation & relationship visualization (frontend-driven)
6. **Agent 6:** ML preparation (learning type, target & feature selection)
7. **Agent 7:** AutoML training, Optuna tuning, model comparison & prediction
8. **Agent 8:** Executive reporting (CSV, PDF, PPTX) & conversational insights

**Key Architectural Reality vs. Documentation:**
- **LangGraph / LangChain (`langgraph`, `langchain`):** Listed in `backend/requirements.txt` and `README.md`, but **NOT IMPLEMENTED** in `backend/app/`. There are zero `StateGraph` definitions, nodes, or edges. Orchestration is implemented imperatively via FastAPI REST endpoints and React page transitions.
- **LLM Integration:** Handled via direct `httpx` REST calls in `backend/app/tools/llm_client.py` with multi-provider fallback (`Mistral AI` → `Groq` → `xAI Grok` → `Google Gemini` 3-model chain) and deterministic Python fallbacks when LLMs are unavailable.
- **Authentication & Multi-Tenancy:** **NOT IMPLEMENTED.** There is no user model, login, or session ownership check.

---

## 2. Technology Stack

### Frontend (`frontend/package.json`)
- **Framework:** Next.js `16.3.3` (App Router), React `19.2.8`, TypeScript `^5`
- **Styling:** Tailwind CSS `^4` (`@tailwindcss/postcss`), `lucide-react` `^1.38.0`
- **Visualization:** `plotly.js` `^4.0.0`, `react-plotly.js` `^4.1.0`, `recharts` `^3.10.1`
- **Markdown:** `react-markdown` `^10.1.0`

### Backend (`backend/requirements.txt`)
- **Web Framework:** FastAPI `0.141.1`, Uvicorn `0.52.4`, Pydantic `2.13.4`, `pydantic-settings` `2.15.0`
- **Database:** SQLAlchemy `2.0.52`, SQLite (`datalens.db`)
- **HTTP Client:** `httpx` `0.28.1`
- **Data Science & ML:** `pandas` `3.0.5`, `numpy` `2.5.2`, `scipy` `1.18.1`, `statsmodels` `0.15.0`, `scikit-learn` `1.9.0`, `optuna` `4.9.0`, `joblib` `1.5.3`, `openpyxl` `3.1.5`
- **Unused Dependencies in `requirements.txt`:** `langchain`, `langgraph`, `langgraph-checkpoint`, `langgraph-prebuilt`, `langsmith` (installed but not imported in `backend/app/`).

---

## 3. Complete Repository Structure

```text
Ai_Data_Analiser/
├── .env / .env.example                 # Environment variables (LLM keys, DATABASE_URL)
├── .gitignore                          # Git ignore rules
├── README.md                           # Project documentation
├── run.bat                             # Windows 1-click startup script
├── backend/
│   ├── requirements.txt                # Python dependencies
│   ├── sample_data/                    # Demo CSVs (customer_churn, ecommerce_sales, healthcare_diagnostics)
│   ├── tests/                          # Pytest suite (health + API tests)
│   └── app/
│       ├── main.py                     # FastAPI app, CORS, router registration, health endpoints
│       ├── config/config.py            # Pydantic BaseSettings
│       ├── database/database.py        # SQLAlchemy engine, SessionLocal, Base, get_db
│       ├── models/dataset.py           # ORM models: AnalysisSession, DatasetMetadata
│       ├── schemas/dataset.py          # Pydantic response schemas
│       ├── api/
│       │   ├── datasets.py             # /api/datasets/* (upload, demo, sessions)
│       │   ├── analysis.py             # /api/analysis/{session_id}/agent-* (1090+ lines)
│       │   └── analysis_append.py      # DUPLICATED/UNUSED: agent-7/result & predict
│       ├── agents/                     # LLM prompt & fallback wrappers
│       │   ├── ingestion_agent.py      # Agent 1 relationship & plan recommendation
│       │   ├── combination_agent.py    # Agent 1 NL-to-combination-plan
│       │   ├── cleaning_agent.py       # Agent 2 cleaning recommendations
│       │   ├── research_agent.py       # Agent 4 statistical summary & Q&A
│       │   ├── ml_agent.py             # Agent 6 learning type & feature/target recommendation
│       │   └── automl_agent.py         # Agent 7 model recommendation & result explanation
│       └── tools/                      # Deterministic execution engines
│           ├── llm_client.py           # Multi-provider async/sync LLM client
│           ├── profiling.py            # Dataset profiling & schema inspection
│           ├── combination.py          # Deterministic JOIN / CONCATENATE execution
│           ├── quality.py              # Missing, duplicate, outlier detection & cleaning
│           ├── statistics.py           # Descriptive, categorical, correlations, hypothesis tests
│           ├── relationship_analysis.py# Relationship/correlation helpers
│           ├── ml_prep.py              # ML metadata & target/feature helpers
│           ├── automl.py               # Sklearn/XGB/LGBM model registry & evaluation
│           ├── diagnosis.py            # Optuna tuning, CV, leakage & overfitting diagnosis
│           ├── diagnosis_ai.py         # AI explanation for diagnosis
│           ├── agent8_reporting.py     # Agent 8 dashboard/insights orchestration
│           ├── agent8_csv.py           # CSV export
│           ├── agent8_pdf.py           # PDF export
│           ├── agent8_ppt.py           # PPTX export
│           ├── chart_renderer.py       # Chart rendering utilities
│           └── report_generator.py     # Report generation utilities
└── frontend/
    ├── package.json
    ├── app/
    │   ├── layout.tsx                  # Root layout + ToastProvider
    │   ├── page.tsx                    # Landing page (851 lines, interactive demo)
    │   └── analysis/
    │       ├── page.tsx                # Session creation / upload / demo selection
    │       └── [sessionId]/
    │           ├── agent-1/ (page.tsx, result/page.tsx)
    │           ├── agent-2/ (page.tsx, result/page.tsx)
    │           ├── agent-3/page.tsx
    │           ├── agent-4/page.tsx
    │           ├── agent-5/page.tsx
    │           ├── agent-6/page.tsx
    │           ├── agent-7/ (page.tsx, result/page.tsx)
    │           └── agent-8/page.tsx
    ├── components/
    │   ├── layout/ (AppHeader.tsx, AppLayout.tsx)
    │   ├── ui/ (ActivityLog.tsx, Button.tsx, Card.tsx, StatusBadge.tsx, Toast.tsx)
    │   └── workflow/ (AgentDetailPanel.tsx, AgentNode.tsx, AgentResultLayout.tsx, AgentWorkflow.tsx)
    └── types/workflow.ts
```

**Duplicated / Unused Files:**
- `backend/app/api/analysis_append.py`: **DUPLICATED / UNUSED** — defines `GET /{session_id}/agent-7/result` and `POST /{session_id}/agent-7/predict/{model_id}`, which are already defined in `backend/app/api/analysis.py` (lines 897 & 928) and `analysis_append.py` is not imported in `main.py`.
- `backend/app/services/` and `backend/app/workflow/`: **EMPTY** (only `__init__.py`).

---

## 4. Existing Feature Inventory

| Feature | Frontend | Backend / Agent | Status | Evidence & Issues |
|---|---|---|---|---|
| **Dataset Upload (CSV, XLSX, XLS)** | `app/analysis/page.tsx` | `POST /api/datasets/upload` | **IMPLEMENTED** | `datasets.py:25`. Note: `frontend/app/page.tsx:57` claims JSON is supported, but `datasets.py:18` rejects `.json`. |
| **Demo Dataset Loading** | `app/analysis/page.tsx` | `POST /api/datasets/demo/{key}` | **IMPLEMENTED** | `datasets.py:104` (`churn`, `sales`, `health`). |
| **Dataset Profiling & Combination** | `agent-1/page.tsx`, `result/page.tsx` | `ingestion_agent.py`, `combination.py` | **IMPLEMENTED** | Supports `JOIN` and `CONCATENATE` with human-in-the-loop plan approval. |
| **Data Quality & Cleaning** | `agent-2/page.tsx`, `result/page.tsx` | `cleaning_agent.py`, `quality.py` | **IMPLEMENTED** | Missing imputation (median/mean/mode/drop), outlier capping/removal, duplicate removal. |
| **Cleaning Validation & Export** | `agent-3/page.tsx` | `GET /agent-3/validate`, `/download` | **IMPLEMENTED** | Re-validates cleaned dataset and allows CSV download. |
| **Statistical Analysis & Q&A** | `agent-4/page.tsx` | `statistics.py`, `research_agent.py` | **IMPLEMENTED** | Descriptive stats, Pearson/Spearman correlations, hypothesis tests, NL Q&A grounded in computed stats. |
| **Relationship Visualization** | `agent-5/page.tsx` | `relationship_analysis.py` | **IMPLEMENTED** | Interactive charts (Plotly / Recharts). |
| **ML Preparation** | `agent-6/page.tsx` | `ml_agent.py`, `ml_prep.py` | **IMPLEMENTED** | Supervised/unsupervised recommendation, target & feature selection. |
| **AutoML & Optuna Tuning** | `agent-7/page.tsx`, `result/page.tsx` | `automl.py`, `diagnosis.py`, `automl_agent.py` | **IMPLEMENTED** | 5-fold CV (`StratifiedKFold`/`KFold`), leakage check (`|corr| > 0.98`), overfitting detection, `.pkl` persistence, live prediction endpoint. |
| **Executive Reporting (CSV/PDF/PPTX)** | `agent-8/page.tsx` | `agent8_reporting.py`, `agent8_pdf.py`, `agent8_ppt.py` | **IMPLEMENTED** | Multi-format export + conversational chat (`POST /agent-8/chat`). |
| **LangGraph StateGraph** | N/A | `requirements.txt` | **NOT IMPLEMENTED** | Listed in dependencies/docs, but zero code usage. |
| **Authentication / Multi-user** | N/A | N/A | **NOT IMPLEMENTED** | No user accounts, JWT, or session isolation. |

---

## 5. Multi-Agent Architecture

### Actual Architecture (Imperative FastAPI + Tool-Grounded LLM)
Rather than a LangGraph `StateGraph`, each agent is a Python module in `backend/app/agents/` invoked by FastAPI route handlers in `backend/app/api/analysis.py`. State is persisted as JSON strings in SQLite (`AnalysisSession.agent*_state_json`).

```mermaid
flowchart LR
    U[User / Next.js UI] --> A1[Agent 1: Ingestion & Combination]
    A1 -->|Human Approval| A2[Agent 2: Quality & Cleaning]
    A2 -->|Human Approval| A3[Agent 3: Validation & Export]
    A3 --> A4[Agent 4: Statistics & Research]
    A4 --> A5[Agent 5: Relationship Viz]
    A5 --> A6[Agent 6: ML Prep]
    A6 -->|Human Approval| A7[Agent 7: AutoML & Diagnosis]
    A7 --> A8[Agent 8: Reporting & Chat]
```

**LLM Fallback Chain (`backend/app/tools/llm_client.py`):**
1. **Mistral AI** (`MISTRAL_MODEL`)
2. **GroqCloud** (`GROQ_MODEL`)
3. **xAI Grok** (`GROK_MODEL`)
4. **Google Gemini** (`gemini-3.8-flash` → `gemini-3.5-flash-lite` → `gemini-3.1-flash-lite`)
5. **Deterministic Python Fallback** (e.g., rule-based cleaning in `cleaning_agent.py`, default model list in `automl_agent.py`).

**Note:** `ingestion_agent.py` imports `httpx` directly; it should be audited to ensure all LLM calls route through `llm_client.py` consistently.

---

## 6. Backend & API Audit

- **Routers:** `datasets.router` (`/api/datasets`) and `analysis.router` (`/api/analysis`).
- **Health Checks:** `GET /api/health`, `GET /api/health/db` (`main.py:31-42`).
- **CORS:** Restricted to `settings.CORS_ORIGINS` (`["http://localhost:3000"]`).
- **Issues Found:**
  1. **Duplicate File:** `backend/app/api/analysis_append.py` duplicates `agent-7/result` and `agent-7/predict/{model_id}`.
  2. **Monolithic Route File:** `backend/app/api/analysis.py` is >1,090 lines; should be split per agent.
  3. **Synchronous Blocking:** Several CPU-heavy pandas/sklearn operations run inside `async def` endpoints or synchronously without background task queues (e.g., Celery/ARQ), which can block the event loop under concurrent load.

---

## 7. Database Audit

**ORM:** SQLAlchemy (`backend/app/models/dataset.py`) with SQLite (`datalens.db`).

```mermaid
erDiagram
    ANALYSIS_SESSIONS ||--o{ DATASET_METADATA : "has many"
    ANALYSIS_SESSIONS {
        string id PK
        datetime created_at
        string status
        string combined_dataset_path
        string agent1_state_json
        integer agent2_attempts
        float agent2_quality_score
        string agent2_state_json
        string agent4_state_json
        string agent6_state_json
        string agent7_state_json
        string agent8_state_json
    }
    DATASET_METADATA {
        string id PK
        string session_id FK
        string original_filename
        string internal_path
        integer file_size_bytes
        string mime_type
        datetime created_at
    }
```

**Limitations:**
- **No User/Project tables:** Cannot isolate data between users.
- **JSON Blob State:** Storing agent states as raw `String` JSON columns prevents SQL-level querying, indexing, or schema enforcement.
- **No Versioning / Undo-Redo:** Overwriting `combined_dataset_path` or `agent2_state_json` lacks immutable transformation history.

---

## 8. Frontend & UI/UX Audit

- **Design Language:** Modern SaaS aesthetic (Tailwind CSS, `bg-gray-50`, indigo/blue/purple gradients, `lucide-react` icons, `AgentWorkflow` horizontal stepper).
- **Pages:** Landing page (`/`), Session Hub (`/analysis`), and dedicated pages for Agents 1–8 (`/analysis/[sessionId]/agent-1` through `agent-8`, plus `/result` subpages for Agents 1, 2, and 7).
- **Visual & Content Discrepancy:** `frontend/app/page.tsx:57` advertises `JSON` support, which is not supported by the backend upload validator.
- **Visual Verification:** **NOT VERIFIED** (per audit-only rules, no dev server was started).

---

## 9. Security Audit

| Finding | Severity | Evidence & Details |
|---|---|---|
| **No Authentication / Authorization** | **Critical** | Any user with a `session_id` UUID can access, modify, or download any session's data and models. |
| **CORS Hardcoded to Localhost** | **Low** | `CORS_ORIGINS = ["http://localhost:3000"]` in `config.py:24`; must be configurable via `.env` for production. |
| **File Upload Validation** | **Low (Good)** | `datasets.py:45-71` validates extension, MIME type, non-empty size, and `MAX_UPLOAD_SIZE_MB` (50MB), and generates UUID filenames to prevent path traversal. |
| **Prompt Injection Mitigation** | **Medium** | System prompts instruct the LLM to ignore embedded instructions in dataset values, which is good practice, though not foolproof. |

---

## 10. Testing Audit

- **Existing Tests (`backend/tests/`):**
  - `test_health.py`: Tests `/api/health` and `/api/health/db`.
  - `api/test_datasets.py`, `api/test_agent1.py`, `api/test_agent1_combination.py`, `api/test_agent2_cleaning.py`.
- **Gaps:**
  - **No tests for Agents 3, 4, 5, 6, 7, 8** in `backend/tests/api/`.
  - **No frontend tests** (no Jest, React Testing Library, or Playwright E2E).
  - **No LLM mocking suite** for deterministic CI/CD verification of fallback chains.

---

## 11. Performance & Scalability

- **In-Memory Pandas:** Entire CSV/Excel files are loaded into memory (`pd.read_csv` / `pd.read_excel`). Large files (>500MB) will cause OOM errors; Polars or chunked processing is not implemented.
- **SQLite Concurrency:** SQLite (`check_same_thread=False`) is suitable for single-user local demos but will hit write-lock bottlenecks under concurrent multi-user traffic.
- **Optuna / AutoML Blocking:** Long-running hyperparameter tuning runs synchronously in request handlers, risking HTTP timeouts.

---

## 12. Feature Gap Analysis

- **Already Implemented:** Multi-file upload, demo datasets, Agent 1–8 end-to-end pipeline, deterministic stats & AutoML, multi-provider LLM fallback, PDF/PPTX/CSV export.
- **Partially Implemented:** Agent orchestration (documented as LangGraph, implemented as FastAPI routes).
- **Missing:** User authentication, dataset versioning/undo-redo, background job queue (Celery/ARQ), Polars/large-file streaming, frontend automated tests.

---

## 13. Recommended New Features (Prioritized)

1. **Background Task Queue (FastAPI `BackgroundTasks` / Celery):** Offload Agent 7 AutoML & Optuna tuning to prevent HTTP timeouts.
2. **Dataset Versioning & Undo/Redo:** Store immutable transformation snapshots per cleaning step.
3. **Authentication & Workspace Isolation:** Add JWT auth and `user_id` foreign keys on `AnalysisSession`.
4. **JSON File Support:** Add `.json` parsing in `datasets.py` and `profiling.py` to match the landing page claim.

---

## 14. UI Redesign Recommendations

1. **Sync Landing Page Claims:** Update `frontend/app/page.tsx:57` to accurately reflect `CSV, XLSX, XLS` (or implement JSON).
2. **Global Progress & Job Polling:** Add a persistent progress indicator for long-running Agent 7 AutoML jobs.
3. **Responsive Mobile Stepper:** `AgentWorkflow.tsx:13` uses `min-w-[800px]`, which forces horizontal scrolling on mobile; add a compact vertical stepper on small screens.

---

## 15. Research Improvements ("Auditable Tabular Analysis with Tool-Grounded LLM Agents and Human Approval Gates")

- **Supported Claims:**
  - *Tool-Grounded Execution:* Confirmed — `research_agent.py`, `cleaning_agent.py`, and `automl_agent.py` receive pre-computed JSON statistics/metadata rather than raw data, preventing LLM calculation hallucinations.
  - *Human Approval Gates:* Confirmed — Agents 1, 2, and 6 require explicit user confirmation before executing joins, cleaning, or ML training.
- **Gaps for Paper:**
  - Add an **Audit Log Table** in SQLite recording every LLM prompt, response, tool output hash, and human approval timestamp for full reproducibility.
  - Build an **Automated Evaluation Harness** measuring tool-selection accuracy, fallback rate, and latency across the 4 LLM providers.

---

## 16. Prioritized Implementation Roadmap

- **Phase 1 (Correctness & Cleanup):** Remove `analysis_append.py`, split `analysis.py` into modular routers, fix `page.tsx` JSON claim.
- **Phase 2 (Reliability & Security):** Add JWT authentication, background task queue for AutoML, and expanded `pytest` coverage for Agents 3–8.
- **Phase 3 (Research & Auditability):** Add immutable `AuditLog` & dataset versioning tables, plus automated benchmarking scripts.
- **Phase 4 (Scale & UI/UX):** Migrate SQLite → PostgreSQL for production, add Polars for large datasets, and make `AgentWorkflow` mobile-responsive.

---

## 17. Risks & Dependencies

- **LLM API Rate Limits:** Mitigated by the 4-provider fallback chain (Mistral → Groq → Grok → Gemini 3-model chain) + deterministic fallbacks.
- **SQLite Write Locks:** High risk if deployed to multiple concurrent users without migrating to PostgreSQL.

---

## 18. Final Recommendations

1. **Clean up `analysis_append.py`** immediately to avoid developer confusion.
2. **Add `pytest` coverage for Agents 3–8** with mocked `llm_client` responses.
3. **Implement an `AuditLog` table** to directly strengthen your research paper's auditability and reproducibility claims.
