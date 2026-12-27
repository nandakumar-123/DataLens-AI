# DataLens AI

> **Auditable Multi-Agent Tabular Data Analytics, MCP Database Connectors & AutoML Platform**

DataLens AI is a full-stack analytics and machine learning platform built with **Next.js 16** and **FastAPI**. It coordinates **8 specialized analytical agents** with human approval gates, **11 Model Context Protocol (MCP) database connectors**, 5-dimension data quality intelligence, FDR-corrected statistics, backtested forecasting, explainable AutoML, drift monitoring, and reproducible reporting.

---

## Highlights

- **Multi-Format & Web Ingestion:** Upload `CSV`, `XLSX`, `XLS`, `JSON`, `Parquet`, or `TXT` files (validated by an 8-point safety & schema gate) or collect real tabular datasets from the web.
- **11 MCP Database Connectors:** Browse schemas, preview bounded rows, run validated read-only queries / AI SQL Copilot, and import tables into the workflow via Polars.
- **8-Agent Analytical Pipeline:** Every transformation is logged with SHA-256 dataset versioning, human approval gates, and reproducible exports.
- **Explainable AutoML & Model Governance:** 36+ classification, regression, and clustering algorithms with live SSE progress, Out-of-Fold (OOF) metrics, Brier score calibration, Error Analysis Inspector, global/local SHAP explanations, What-If Scenario Simulator, Experiment Tracking, Champion/Challenger promotion, and PSI/KS batch drift detection.
- **Security Hardening:** Isolated subprocess Python Notebook Studio (stripped environment secrets, AST/import allowlists, timeouts, output caps), SSRF per-hop redirect blocking, bounded streaming uploads, CSV formula-injection neutralization, canonical path-containment checks, read-only SQL enforcement, per-IP rate limiting, and strict API security headers.

---

## 8-Agent Architecture

| Agent | Role | Key Capabilities |
| :--- | :--- | :--- |
| **Agent 1** | Multi-Format & MCP Ingestion | Polars profiling, key-overlap detection, approved `JOIN` / `CONCATENATE` plans |
| **Agent 2** | 5D Quality & Smart Cleaning | Completeness, Uniqueness, Validity, Consistency & ML Readiness scores, diff preview, SLA checks, 1-click Undo |
| **Agent 3** | Validation & Export Gate | Schema audit, missing-value check, normalized UTF-8 CSV export |
| **Agent 4** | Statistics, Anomalies & Q&A | Correlations, Welch T-Test, ANOVA, Chi-Square (Fisher exact fallback), Benjamini–Hochberg FDR, effect sizes, Isolation Forest anomalies, number-verified Q&A |
| **Agent 5** | Relationships & Forecasting | Interactive Plotly explorer, chronological time-series forecasting with MAE / RMSE / MAPE backtesting |
| **Agent 6** | ML Prep & Leakage Guard | Supervised/unsupervised guidance, class-imbalance detection, numeric & categorical leakage checks, separate raw vs. engineered feature tracking |
| **Agent 7** | AutoML, XAI & Drift Monitor | 36+ algorithms, SSE progress, targeted model improvement, Error Analysis Inspector, global/local SHAP, What-If Simulator, standalone `.pkl` / `.zip` bundles, PSI/KS drift checks |
| **Agent 8** | Reports & Notebook Studio | PDF, PPTX, CSV (formula-safe), Markdown, and `.ipynb` exports; isolated-subprocess Python cell runner |

---

## Supported MCP Database Connectors (11)

| Category | Databases |
| :--- | :--- |
| **SQL** | MySQL, PostgreSQL, SQLite, Microsoft SQL Server, MariaDB |
| **Cloud PostgreSQL** | Supabase, Neon PostgreSQL |
| **NoSQL & Analytical** | MongoDB, Redis, ClickHouse, DuckDB |

> **Compatibility notes:**
> - CockroachDB, TimescaleDB, Railway Postgres, and Render Postgres work via the **PostgreSQL** connector.
> - TiDB and PlanetScale work via the **MySQL** connector.
> - Encrypted/cloud **Microsoft SQL Server** connections on Windows require **Microsoft ODBC Driver 18 for SQL Server**.
> - Optional local test databases are defined in [`docker-compose.databases.yml`](docker-compose.databases.yml).

### Connecting a Local Database to the Hosted Website

A cloud server (e.g. Render) cannot directly reach `localhost` on your personal computer. DataLens AI supports three safe ways to connect:

1. **Local Database Bridge (Recommended for PC-local databases):**
   - In **Connect Database via MCP**, choose **B. Local Database (Bridge)** and click **Generate Bridge Token** (15-minute short-lived token).
   - Click **Download Bridge (.zip)**, extract it anywhere, and install once:
     ```bash
     pip install -r requirements_bridge.txt
     ```
   - Run the generated command inside that extracted folder (no GitHub clone or inbound firewall ports required):
     ```bash
     python datalens_bridge.py --server https://datalens-ai-api-main.onrender.com --token <BRIDGE_TOKEN>
     ```
   - Once the UI shows **Bridge Connected**, test and connect using `localhost` as normal. Click **Disconnect Bridge** when finished.
2. **Guided ngrok TCP Tunnel (Optional):**
   - Create a **read-only** database user first (never expose `root`).
   - Run `ngrok tcp 3306` (MySQL), `ngrok tcp 5432` (PostgreSQL), `ngrok tcp 27017` (MongoDB), or `ngrok tcp 6379` (Redis), then paste the generated `0.tcp.*.ngrok.io` host and port. The tunnel stops immediately when you close ngrok.
3. **Database File Upload:**
   - Upload `.db`, `.sqlite`, `.sqlite3`, or `.duckdb` files directly under **C. Database File Upload**.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | Next.js `16.3.3` (App Router), React `19.2.8`, TypeScript, Tailwind CSS `v4`, Recharts, Plotly.js, Lucide React, Playwright |
| **Backend** | FastAPI, Uvicorn, Python `3.13`, SQLAlchemy `2`, Alembic, SQLite |
| **Data & ML** | Polars, Pandas, NumPy, SciPy, Scikit-learn, Joblib, Optuna, OpenPyXL, Python-PPTX, FPDF2 |
| **AI / LLM** | Multi-provider fallback client (`Mistral AI` → `Groq` → `xAI Grok` → `Google Gemini`) with TTL response cache & provider cooldown |
| **MCP** | Official MCP Python server/client SDK (`unified_server.py`, `client_manager.py`) with Fernet-encrypted credentials |

---

## Project Structure

```text
DataLens-AI/
├── backend/
│   ├── alembic/                    # Database migrations
│   ├── app/
│   │   ├── agents/                 # LLM prompt wrappers & fallbacks (Agents 1–8)
│   │   ├── api/                    # FastAPI routes (datasets, analysis, connectors)
│   │   ├── config/                 # Pydantic settings & env loader
│   │   ├── database/               # SQLAlchemy engine & session setup
│   │   ├── mcp/                    # Unified MCP server, client, security & 11 adapters
│   │   ├── models/                 # ORM models (sessions, datasets, versions, audit, experiments)
│   │   ├── schemas/                # Pydantic response schemas
│   │   ├── tools/                  # Deterministic engines (AutoML, SHAP, drift, stats, security, notebook runner)
│   │   └── main.py                 # App entrypoint, CORS, rate limiter & security headers
│   ├── sample_data/                # Demo CSV datasets (churn, ecommerce, healthcare)
│   ├── tests/                      # Unit & API pytest suites
│   └── requirements.txt
├── frontend/
│   ├── app/                        # Next.js App Router pages (/, /analysis, /benchmarks, Agent 1–8, experiments)
│   ├── components/                 # Brand logo, landing showcase, DB connector modal, workflow & UI components
│   ├── lib/api/                    # Typed API clients
│   ├── public/images/              # Local static assets
│   ├── tests/e2e/                  # Playwright E2E suite
│   └── package.json
├── docs/                           # Additional documentation (e.g., MCP_DATABASE_CONNECTORS.md)
├── docker-compose.databases.yml    # Optional local DB test stack for MCP connectors
├── .env.example                    # Environment variable template
└── run.bat                         # Windows startup helper
```

---

## Getting Started

### Prerequisites
- **Python** `3.10+` (`3.13` recommended)
- **Node.js** `18+` and `npm`
- **Git**

### 1. Clone & Configure Environment
```bash
git clone https://github.com/nandakumar-123/DataLens-AI.git
cd DataLens-AI
cp .env.example .env
```

Fill in the keys you use in `.env`:

```env
# LLM Providers (at least one optional; deterministic fallbacks work without keys)
MISTRAL_API_KEY=your_mistral_api_key
GROQ_API_KEY=your_groq_api_key
GROK_API_KEY=your_grok_api_key
GEMINI_API_KEY=your_gemini_api_key

# Database
DATABASE_URL=sqlite:///./datalens.db

# Generate a persistent key for MCP connector credential encryption:
# python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
MCP_ENCRYPTION_KEY=your_fernet_encryption_key
```

### 2. Run Backend (FastAPI)
Always start Uvicorn from inside `backend/` so relative `sqlite:///./datalens.db` resolves to `backend/datalens.db`:

```bash
cd backend
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

- API: `http://127.0.0.1:8000`
- Swagger UI: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/api/health`

### 3. Run Frontend (Next.js)
```bash
cd frontend
npm install
npm run dev
```

- Web App: `http://localhost:3000`
- Analysis Studio: `http://localhost:3000/analysis`
- ML Benchmarks: `http://localhost:3000/benchmarks`

> **Windows shortcut:** You can also run `.\run.bat` from the repo root.

---

## Testing & Verification

### Backend Tests (Pytest)
Run sequentially from `backend/` using a temporary SQLite database so local records in `backend/datalens.db` are never modified:

```bash
cd backend
pytest tests/unit/test_security_hardening.py -v
pytest tests/unit/test_mcp_fixes.py tests/api/test_all_11_databases.py tests/api/test_mcp_connectors.py -v
pytest tests/unit/test_phase3_features.py tests/api/test_security.py tests/api/test_agents_3_to_8.py -v
```

### Frontend Build & E2E
```bash
cd frontend
npm run build
npx playwright test
```

---

## Deployment & Security Notes

- Set **`CORS_ORIGINS`** on the backend host to include your deployed frontend origin (defaults to `localhost:3000` and `127.0.0.1:3000`).
- Set **`NEXT_PUBLIC_API_URL`** on the frontend host to point to your deployed backend `/api` URL.
- Set a persistent **`MCP_ENCRYPTION_KEY`** in production so saved DB connector credentials remain decryptable across restarts.
- Use a persistent disk or PostgreSQL **`DATABASE_URL`** on ephemeral/serverless hosts.
- For public multi-user deployments, enable **`STRICT_SESSION_AUTH=true`** (after wiring full frontend token persistence for SSE/downloads), run Notebook Studio inside an OS container/microVM, and place rate limiting behind a reverse proxy or Redis.
- **Note:** Currently some download and SSE helper URLs in `frontend/lib/api/analysis.ts` and `frontend/lib/api/datasets.ts` still reference `localhost:8000` / `127.0.0.1:8000` and should be updated to use `NEXT_PUBLIC_API_URL` before deploying remotely.

---

## License

MIT License
