# DataLens AI — MCP Multi-Database Connector Guide

## 1. Supported Databases (11 Engines)

| Category | Database | Driver / Package | Default Port | Deployment |
|---|---|---|---|---|
| SQL | **MySQL** | `pymysql` | `3306` | Local or Remote |
| SQL | **PostgreSQL** | `psycopg2-binary` | `5432` | Local or Remote |
| SQL | **SQLite** | Python stdlib `sqlite3` (`?mode=ro`) | N/A | Local file / Browser upload |
| SQL | **Microsoft SQL Server** | `pyodbc` (ODBC Driver 17/18) | `1433` | Local or Remote |
| SQL | **MariaDB** | `pymysql` (MySQL wire protocol) | `3306` | Local or Remote |
| NoSQL & Analytical | **MongoDB** | `pymongo` | `27017` | Local or Remote (`mongodb+srv://`) |
| NoSQL & Analytical | **Redis** | `redis` | `6379` | Local or Remote |
| NoSQL & Analytical | **ClickHouse** | `clickhouse-connect` | `8123` / `8443` | Local or Remote |
| NoSQL & Analytical | **DuckDB** | `duckdb` | N/A | Local `.duckdb` file or `:memory:` |
| Cloud PostgreSQL | **Supabase** | `psycopg2-binary` (`sslmode=require`) | `5432` / `6543` | Remote Cloud |
| Cloud PostgreSQL | **Neon PostgreSQL** | `psycopg2-binary` (`sslmode=require`) | `5432` | Remote Cloud |

---

## 2. MCP Architecture & LangGraph Integration

- **Unified MCP Server (`backend/app/mcp/unified_server.py`):** Built on official `mcp==2.3.0` (`MCPServer`), exposing:
  - **10 MCP Tools:** `test_connection`, `list_databases`, `list_schemas`, `list_tables`, `get_table_schema`, `preview_table_data`, `get_table_statistics`, `execute_readonly_query`, `import_table`, `disconnect_database` (plus `connect_database`).
  - **MCP Resources:** `datalens://providers` and `datalens://connection/{connection_id}/status`.
- **MCP Client Manager (`backend/app/mcp/client_manager.py`):** Invokes tools via official `mcp.client.session.ClientSession` over memory streams with a strict 25s timeout guard.
- **LangGraph + Polars Import Workflow (`backend/app/workflow/mcp_workflow.py`):** Compiles a LangGraph `StateGraph` (`fetch_metadata` → `import_via_polars`) that exports single or multiple selected tables using Polars and registers them as standard DataLens AI datasets for **Agents 1–8**.

---

## 3. Environment Variables

Configure in root `.env` (see `.env.example`):

```env
MCP_ENCRYPTION_KEY=<32-byte-url-safe-base64-fernet-key>
MCP_MAX_IMPORT_ROWS=100000
STRICT_SESSION_AUTH=false
```

Generate a Fernet key with:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

---

## 4. Security Model

- **Encrypted Storage:** Credentials are encrypted with Fernet in SQLite `database_connections.encrypted_config` and never stored in browser storage or returned in API responses.
- **Tenant / User Isolation:** Every connection is scoped by `owner_token` (`X-Session-Token`); cross-user access returns `403 Forbidden`.
- **Disconnect Cleanup:** Calling `/api/connectors/{id}/disconnect` closes driver handles and wipes `encrypted_config`.
- **Read-Only Enforcement & SQLi Protection:** SQL adapters open read-only sessions; `execute_readonly_query` blocks `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `TRUNCATE`, `CREATE`, `EXEC`, and multi-statement queries; identifiers are validated against strict allowlists.
- **SSRF Protection:** Blocks cloud metadata endpoints (`169.254.169.254`, `metadata.google.internal`) and link-local/multicast IPs.

---

## 5. Database-Specific Limitations

- **Microsoft SQL Server:** Requires an installed ODBC Driver for SQL Server (`ODBC Driver 18 for SQL Server` or `17`) on the backend host OS.
- **Redis:** Maps Redis DB indices (`0`–`15`) as databases, key types (`all_keys`, `hash`, `string`, `list`, `set`, `zset`) as schemas, and bounded `SCAN` keys + `*` (all scanned keys) as selectable tables.
- **SQLite & DuckDB:** File-based databases require local paths accessible to the backend or upload via `/api/connectors/upload-sqlite`.

---

## 6. Testing

Run all automated tests (including real local SQLite & DuckDB integration tests and mocked network-DB tests):
```bash
cd backend
..\.venv\Scripts\python.exe -m pytest -v
```

To spin up local Docker instances for network DB testing:
```bash
docker compose -f docker-compose.databases.yml up -d
```
