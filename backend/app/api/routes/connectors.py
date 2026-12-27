import io
import os
import uuid
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import extract_session_token
from app.config.config import settings
from app.database.database import get_db
from app.mcp.adapters.registry import PROVIDER_CATALOG, SUPPORTED_DB_TYPES
from app.mcp.bridge import bridge_manager
from app.mcp.client_manager import call_mcp_tool, list_mcp_resources, list_mcp_tools
from app.mcp.unified_server import is_adapter_active
from app.mcp.security import redact_secrets
from app.models.dataset import AnalysisSession, DatabaseConnection, DatasetMetadata
from app.tools.audit import record_audit_event, record_dataset_version
from app.tools.crypto import decrypt_credentials, encrypt_credentials
from app.tools.security import read_upload_bounded, sanitize_download_filename
from app.workflow.mcp_workflow import mcp_import_graph

router = APIRouter(
    prefix="/api/connectors",
    tags=["connectors"],
)

_DEFAULT_PORTS: Dict[str, Optional[int]] = {
    p["id"]: p["default_port"] for p in PROVIDER_CATALOG
}


class ConnectorCredentialsRequest(BaseModel):
    db_type: str
    host: Optional[str] = None
    port: Optional[int] = None
    username: Optional[str] = None
    password: Optional[str] = None
    database: Optional[str] = None
    uri: Optional[str] = None
    file_path: Optional[str] = None
    auth_mode: Optional[str] = None
    sslmode: Optional[str] = None
    use_ssl: bool = False
    db: Optional[int] = None
    bridge_id: Optional[str] = None


class ReadonlyQueryRequest(BaseModel):
    query: str
    database: Optional[str] = None
    limit: int = 100


class NaturalLanguageSqlRequest(BaseModel):
    question: str
    database: Optional[str] = None
    schema_name: Optional[str] = None
    table: str
    limit: int = 100


class ImportDatasetRequest(BaseModel):
    database: Optional[str] = None
    schema_name: Optional[str] = None
    table: Optional[str] = None
    tables: Optional[List[str]] = None
    max_rows: Optional[int] = None


def _validate_db_type(raw_type: str) -> str:
    key = (raw_type or "").lower().strip()
    if key not in SUPPORTED_DB_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported database type '{raw_type}'. Supported: {', '.join(sorted(SUPPORTED_DB_TYPES))}.",
        )
    return key


def _build_safe_display_label(req: ConnectorCredentialsRequest, db_type: str) -> str:
    if db_type in ("sqlite", "duckdb"):
        raw = (req.file_path or req.database or ":memory:").strip()
        return f"{db_type}://{os.path.basename(raw) or raw}"
    if req.uri:
        parsed = urlparse(req.uri.strip())
        host_part = parsed.hostname or f"{db_type}-host"
        port_part = f":{parsed.port}" if parsed.port else ""
        return f"{db_type}://{host_part}{port_part}"
    port = req.port or _DEFAULT_PORTS.get(db_type)
    port_part = f":{port}" if port else ""
    user_part = f"{req.username}@" if req.username else ""
    return f"{db_type}://{user_part}{req.host or 'localhost'}{port_part}"


def _build_connect_args(
    req: ConnectorCredentialsRequest, db_type: str, connection_id: Optional[str] = None
) -> Dict[str, Any]:
    default_port = _DEFAULT_PORTS.get(db_type)
    if db_type in ("sqlite", "duckdb"):
        file_path = req.file_path or req.database
        if db_type == "sqlite" and not file_path:
            raise HTTPException(status_code=400, detail="SQLite database file path is required.")
        args: Dict[str, Any] = {
            "db_type": db_type,
            "file_path": file_path or ":memory:",
            "database": req.database,
        }
    elif db_type == "redis":
        args = {
            "db_type": db_type,
            "host": req.host or "localhost",
            "port": req.port or default_port or 6379,
            "password": req.password or "",
            "db": req.db if req.db is not None else 0,
            "use_ssl": req.use_ssl,
        }
    elif db_type == "mongodb":
        if not req.uri and not req.host:
            raise HTTPException(status_code=400, detail="MongoDB URI or host is required.")
        args = {
            "db_type": db_type,
            "uri": req.uri,
            "host": req.host,
            "port": req.port or default_port or 27017,
            "username": req.username,
            "password": req.password,
            "database": req.database,
            "use_ssl": req.use_ssl,
        }
    else:
        if not req.uri and not req.host:
            raise HTTPException(status_code=400, detail="Host or connection URI is required.")
        if not req.uri and db_type not in ("mssql",) and not req.username:
            raise HTTPException(status_code=400, detail="Username is required.")
        args = {
            "db_type": db_type,
            "uri": req.uri,
            "host": req.host,
            "port": req.port or default_port,
            "username": req.username,
            "password": req.password or "",
            "database": req.database,
            "auth_mode": req.auth_mode,
            "sslmode": req.sslmode,
            "use_ssl": req.use_ssl,
        }
    if connection_id:
        args["connection_id"] = connection_id
    if req.bridge_id:
        args["bridge_id"] = req.bridge_id
    return args


def _get_authorized_connection(
    connection_id: str,
    request: Request,
    db: Session,
) -> DatabaseConnection:
    conn_rec = db.query(DatabaseConnection).filter(DatabaseConnection.id == connection_id).first()
    if not conn_rec:
        raise HTTPException(status_code=404, detail="Database connection not found.")
    provided = extract_session_token(request)
    if not provided or provided != conn_rec.owner_token:
        raise HTTPException(status_code=403, detail="Access denied: invalid or missing connection owner token.")
    if conn_rec.status != "connected" or not conn_rec.encrypted_config:
        raise HTTPException(status_code=400, detail="Database connection has been disconnected.")
    return conn_rec


async def _ensure_mcp_connected(conn_rec: DatabaseConnection) -> None:
    cfg = decrypt_credentials(conn_rec.encrypted_config)
    cfg["connection_id"] = conn_rec.id
    cfg["db_type"] = conn_rec.db_type
    bridge_id = cfg.get("bridge_id")
    if bridge_id:
        await bridge_manager.call_tool(bridge_id, conn_rec.owner_token, "connect_database", cfg)
    else:
        await call_mcp_tool(conn_rec.db_type, "connect_database", cfg)


async def _call_with_reconnect(conn_rec: DatabaseConnection, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    cfg = decrypt_credentials(conn_rec.encrypted_config)
    bridge_id = cfg.get("bridge_id")
    if bridge_id:
        try:
            return await bridge_manager.call_tool(bridge_id, conn_rec.owner_token, tool_name, args)
        except Exception:
            await _ensure_mcp_connected(conn_rec)
            return await bridge_manager.call_tool(bridge_id, conn_rec.owner_token, tool_name, args)

    if not is_adapter_active(conn_rec.id):
        await _ensure_mcp_connected(conn_rec)
    try:
        return await call_mcp_tool(conn_rec.db_type, tool_name, args)
    except Exception:
        await _ensure_mcp_connected(conn_rec)
        return await call_mcp_tool(conn_rec.db_type, tool_name, args)


@router.get("/providers")
async def list_supported_providers():
    return {"providers": PROVIDER_CATALOG}


@router.post("/upload-sqlite")
async def upload_sqlite_file(file: UploadFile = File(...)):
    """Upload a local SQLite (.db/.sqlite/.sqlite3) or DuckDB (.duckdb) file for MCP browsing."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Database file must have a name.")
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in {".db", ".sqlite", ".sqlite3", ".duckdb"}:
        raise HTTPException(
            status_code=400,
            detail="Unsupported database file extension. Allowed: .db, .sqlite, .sqlite3, .duckdb",
        )
    content = await read_upload_bounded(file)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded database file is empty.")
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    safe_name = f"uploaded_db_{uuid.uuid4().hex}{ext}"
    saved_path = os.path.abspath(os.path.join(settings.UPLOAD_DIR, safe_name))
    with open(saved_path, "wb") as f:
        f.write(content)
    return {
        "file_path": saved_path,
        "original_filename": sanitize_download_filename(file.filename, f"database{ext}"),
        "file_size_bytes": len(content),
    }


@router.get("/{connection_id}/tools")
async def get_connection_mcp_tools(
    connection_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    conn_rec = _get_authorized_connection(connection_id, request, db)
    tools = await list_mcp_tools(conn_rec.db_type)
    return {"db_type": conn_rec.db_type, "tools": tools}


@router.get("/{connection_id}/resources")
async def get_connection_mcp_resources(
    connection_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    conn_rec = _get_authorized_connection(connection_id, request, db)
    resources = await list_mcp_resources(conn_rec.db_type)
    return {"db_type": conn_rec.db_type, "resources": resources}


@router.get("/bridge/download")
async def download_local_bridge_bundle():
    """Returns a standalone, self-contained ZIP bundle so any user can run the Local Database Bridge without cloning the repo."""
    backend_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
    files_to_bundle = [
        ("datalens_bridge.py", "datalens_bridge.py"),
        ("app/mcp/security.py", "app/mcp/security.py"),
        ("app/mcp/adapters/base.py", "app/mcp/adapters/base.py"),
        ("app/mcp/adapters/registry.py", "app/mcp/adapters/registry.py"),
        ("app/mcp/adapters/sql_adapters.py", "app/mcp/adapters/sql_adapters.py"),
        ("app/mcp/adapters/nosql_adapters.py", "app/mcp/adapters/nosql_adapters.py"),
    ]
    config_shim = (
        "import os\n\n"
        "class _BridgeSettings:\n"
        "    UPLOAD_DIR = os.environ.get('DATALENS_UPLOAD_DIR', './data/uploads')\n"
        "    MCP_MAX_IMPORT_ROWS = int(os.environ.get('MCP_MAX_IMPORT_ROWS', '100000'))\n\n"
        "settings = _BridgeSettings()\n"
    )
    requirements_bridge = (
        "websockets>=12.0\n"
        "polars>=1.0.0\n"
        "# Install ONLY the driver for the local database you use:\n"
        "pymysql>=1.1.0          # MySQL / MariaDB\n"
        "psycopg2-binary>=2.9.9  # PostgreSQL\n"
        "pymongo>=4.6.0          # MongoDB\n"
        "redis>=5.0.0            # Redis\n"
        "clickhouse-connect>=0.7 # ClickHouse\n"
        "duckdb>=1.0.0           # DuckDB\n"
    )
    readme_txt = (
        "DataLens AI — Standalone Local Database Bridge\n"
        "==============================================\n\n"
        "No GitHub clone needed! Anyone can run this bridge to connect a PC-local\n"
        "database securely to hosted DataLens AI.\n\n"
        "Steps:\n"
        "1. Extract this ZIP anywhere on your computer.\n"
        "2. Open a terminal inside the extracted folder and install dependencies:\n"
        "     pip install -r requirements_bridge.txt\n"
        "3. Paste and run the command shown in DataLens AI (Connect Database -> Local Bridge):\n"
        "     python datalens_bridge.py --server https://datalens-ai-api-main.onrender.com --token <YOUR_TOKEN>\n\n"
        "Keep the terminal window open while analyzing. Close it anytime to disconnect.\n"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("app/__init__.py", "")
        zf.writestr("app/config/__init__.py", "")
        zf.writestr("app/config/config.py", config_shim)
        zf.writestr("app/mcp/__init__.py", "")
        zf.writestr("app/mcp/adapters/__init__.py", "")
        for rel_src, arc_name in files_to_bundle:
            full_src = os.path.join(backend_root, rel_src)
            if os.path.exists(full_src):
                zf.write(full_src, arcname=arc_name)
        zf.writestr("requirements_bridge.txt", requirements_bridge)
        zf.writestr("README_BRIDGE.txt", readme_txt)
    buf.seek(0)

    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="datalens-bridge.zip"'},
    )


@router.post("/bridge/session")
async def create_bridge_session_endpoint(request: Request):
    """Creates a short-lived authenticated local bridge session for connecting PC-local DBs to hosted DataLens AI."""
    owner_token = extract_session_token(request) or str(uuid.uuid4())
    sess = bridge_manager.create_session(owner_token=owner_token)
    return {
        "bridge_id": sess.bridge_id,
        "bridge_token": sess.bridge_token,
        "owner_token": sess.owner_token,
        "expires_at": datetime.fromtimestamp(sess.expires_at, tz=timezone.utc).isoformat(),
        "expires_in_sec": int(sess.expires_at - sess.created_at),
    }


@router.get("/bridge/{bridge_id}/status")
async def get_bridge_status_endpoint(bridge_id: str, request: Request):
    owner_token = extract_session_token(request)
    sess = bridge_manager.get_authorized_session(bridge_id, owner_token)
    return {
        "bridge_id": sess.bridge_id,
        "connected": sess.is_connected,
        "client_label": sess.client_label,
        "last_heartbeat": datetime.fromtimestamp(sess.last_heartbeat, tz=timezone.utc).isoformat()
        if sess.last_heartbeat
        else None,
        "expires_at": datetime.fromtimestamp(sess.expires_at, tz=timezone.utc).isoformat(),
    }


@router.post("/bridge/{bridge_id}/disconnect")
async def disconnect_bridge_endpoint(bridge_id: str, request: Request):
    owner_token = extract_session_token(request)
    await bridge_manager.disconnect(bridge_id, owner_token)
    return {"disconnected": True, "bridge_id": bridge_id}


@router.websocket("/bridge/ws")
async def bridge_websocket_endpoint(websocket: WebSocket, token: str = Query(...), label: Optional[str] = Query(None)):
    sess = bridge_manager.authenticate_token(token)
    if not sess:
        await websocket.close(code=4401, reason="Invalid or expired bridge token")
        return

    await websocket.accept()
    bridge_manager.attach_ws(sess.bridge_id, websocket, client_label=label)
    try:
        while True:
            msg = await websocket.receive_json()
            mtype = msg.get("type")
            if mtype == "ping":
                bridge_manager.record_heartbeat(sess.bridge_id)
                await websocket.send_json({"type": "pong"})
            elif mtype == "tool_response" and msg.get("request_id"):
                bridge_manager.resolve_response(sess.bridge_id, str(msg["request_id"]), msg)
    except WebSocketDisconnect:
        bridge_manager.detach_ws(sess.bridge_id)
    except Exception:
        bridge_manager.detach_ws(sess.bridge_id)


@router.post("/test")
async def test_database_connection(req: ConnectorCredentialsRequest, request: Request):
    db_type = _validate_db_type(req.db_type)
    args = _build_connect_args(req, db_type)
    try:
        if req.bridge_id:
            owner_token = extract_session_token(request)
            res = await bridge_manager.call_tool(req.bridge_id, owner_token, "test_connection", args)
        else:
            res = await call_mcp_tool(db_type, "test_connection", args)
        return {
            "connected": True,
            "db_type": db_type,
            "server_version": res.get("server_version"),
            "message": f"Successfully connected to {db_type.upper()}.",
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=redact_secrets(str(exc), req.password))


@router.post("/connect")
async def connect_database_endpoint(
    req: ConnectorCredentialsRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    db_type = _validate_db_type(req.db_type)
    owner_token = extract_session_token(request) or str(uuid.uuid4())
    connection_id = str(uuid.uuid4())
    args = _build_connect_args(req, db_type, connection_id=connection_id)

    try:
        if req.bridge_id:
            res = await bridge_manager.call_tool(req.bridge_id, owner_token, "connect_database", args)
        else:
            res = await call_mcp_tool(db_type, "connect_database", args)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=redact_secrets(str(exc), req.password))

    cred_payload = {k: v for k, v in args.items() if k != "connection_id"}
    encrypted_cfg = encrypt_credentials(cred_payload)
    safe_label = _build_safe_display_label(req, db_type)

    conn_rec = DatabaseConnection(
        id=connection_id,
        owner_token=owner_token,
        db_type=db_type,
        display_label=safe_label,
        encrypted_config=encrypted_cfg,
        selected_database=res.get("default_database"),
        status="connected",
    )
    db.add(conn_rec)
    db.commit()

    return {
        "connection_id": connection_id,
        "owner_token": owner_token,
        "db_type": db_type,
        "display_label": safe_label,
        "status": "connected",
        "server_version": res.get("server_version"),
        "default_database": res.get("default_database"),
    }


@router.get("/{connection_id}/databases")
async def list_databases_endpoint(
    connection_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    conn_rec = _get_authorized_connection(connection_id, request, db)
    try:
        return await _call_with_reconnect(conn_rec, "list_databases", {"connection_id": connection_id})
    except Exception as exc:
        raise HTTPException(status_code=400, detail=redact_secrets(str(exc)))


@router.get("/{connection_id}/schemas")
async def list_schemas_endpoint(
    connection_id: str,
    request: Request,
    database: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    conn_rec = _get_authorized_connection(connection_id, request, db)
    try:
        return await _call_with_reconnect(
            conn_rec, "list_schemas", {"connection_id": connection_id, "database": database}
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=redact_secrets(str(exc)))


@router.get("/{connection_id}/tables")
async def list_tables_endpoint(
    connection_id: str,
    request: Request,
    database: Optional[str] = Query(None),
    schema_name: Optional[str] = Query(None, alias="schema"),
    db: Session = Depends(get_db),
):
    conn_rec = _get_authorized_connection(connection_id, request, db)
    try:
        res = await _call_with_reconnect(
            conn_rec,
            "list_tables",
            {"connection_id": connection_id, "database": database, "schema": schema_name},
        )
        if database:
            conn_rec.selected_database = database
            conn_rec.updated_at = datetime.now(timezone.utc)
            db.commit()
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=redact_secrets(str(exc)))


@router.get("/{connection_id}/schema")
async def get_schema_endpoint(
    connection_id: str,
    request: Request,
    table: str = Query(...),
    database: Optional[str] = Query(None),
    schema_name: Optional[str] = Query(None, alias="schema"),
    db: Session = Depends(get_db),
):
    conn_rec = _get_authorized_connection(connection_id, request, db)
    try:
        return await _call_with_reconnect(
            conn_rec,
            "get_table_schema",
            {"connection_id": connection_id, "table": table, "database": database, "schema": schema_name},
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=redact_secrets(str(exc)))


@router.get("/{connection_id}/statistics")
async def get_table_statistics_endpoint(
    connection_id: str,
    request: Request,
    table: str = Query(...),
    database: Optional[str] = Query(None),
    schema_name: Optional[str] = Query(None, alias="schema"),
    db: Session = Depends(get_db),
):
    conn_rec = _get_authorized_connection(connection_id, request, db)
    try:
        return await _call_with_reconnect(
            conn_rec,
            "get_table_statistics",
            {"connection_id": connection_id, "table": table, "database": database, "schema": schema_name},
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=redact_secrets(str(exc)))


@router.get("/{connection_id}/preview")
async def preview_data_endpoint(
    connection_id: str,
    request: Request,
    table: str = Query(...),
    database: Optional[str] = Query(None),
    schema_name: Optional[str] = Query(None, alias="schema"),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    conn_rec = _get_authorized_connection(connection_id, request, db)
    try:
        return await _call_with_reconnect(
            conn_rec,
            "preview_table_data",
            {
                "connection_id": connection_id,
                "table": table,
                "database": database,
                "schema": schema_name,
                "limit": limit,
                "offset": offset,
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=redact_secrets(str(exc)))


@router.post("/{connection_id}/query")
async def execute_readonly_query_endpoint(
    connection_id: str,
    payload: ReadonlyQueryRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    conn_rec = _get_authorized_connection(connection_id, request, db)
    try:
        return await _call_with_reconnect(
            conn_rec,
            "execute_readonly_query",
            {
                "connection_id": connection_id,
                "query": payload.query,
                "database": payload.database,
                "limit": payload.limit,
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=redact_secrets(str(exc)))


@router.post("/{connection_id}/nl-sql")
async def natural_language_sql_endpoint(
    connection_id: str,
    payload: NaturalLanguageSqlRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Translates a plain-English question into a read-only SQL query and executes it safely via MCP."""
    conn_rec = _get_authorized_connection(connection_id, request, db)
    if conn_rec.db_type in ("mongodb", "redis"):
        raise HTTPException(status_code=400, detail=f"NL-to-SQL is supported for SQL databases (not {conn_rec.db_type}).")

    try:
        schema_info = await _call_with_reconnect(
            conn_rec,
            "get_table_schema",
            {
                "connection_id": connection_id,
                "table": payload.table,
                "database": payload.database,
                "schema": payload.schema_name,
            },
        )
        cols = [c.get("name") for c in schema_info.get("columns", []) if c.get("name")]
        safe_limit = max(1, min(int(payload.limit or 100), 200))

        from app.tools.llm_client import call_llm_sync_with_meta, is_llm_available
        from app.mcp.security import validate_identifier

        clean_tbl = validate_identifier(payload.table, "table")
        generated_sql = f"SELECT * FROM {clean_tbl} LIMIT {safe_limit}"

        if is_llm_available() and cols:
            sys_prompt = (
                f"You are a {conn_rec.db_type.upper()} SQL expert. "
                "Write ONE read-only SELECT query answering the user's question. "
                "Output ONLY raw SQL (no markdown fences, no semicolons, no explanations)."
            )
            user_msg = (
                f"Table: {clean_tbl}\nColumns: {', '.join(cols[:40])}\n"
                f"Question: {payload.question}\nAlways include LIMIT {safe_limit}."
            )
            try:
                sql_text, _, _ = call_llm_sync_with_meta(
                    messages=[{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}],
                    temperature=0.0,
                    timeout=20.0,
                )
                candidate = sql_text.strip().rstrip(";")
                if candidate.upper().startswith(("SELECT", "WITH")):
                    generated_sql = candidate
            except Exception:
                pass

        res = await _call_with_reconnect(
            conn_rec,
            "execute_readonly_query",
            {
                "connection_id": connection_id,
                "query": generated_sql,
                "database": payload.database,
                "limit": safe_limit,
            },
        )
        return {
            "sql": generated_sql,
            "columns": res.get("columns", []),
            "rows": res.get("rows", []),
            "returned_rows": res.get("returned_rows", 0),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=redact_secrets(str(exc)))


@router.post("/{connection_id}/import")
async def import_data_endpoint(
    connection_id: str,
    payload: ImportDatasetRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    conn_rec = _get_authorized_connection(connection_id, request, db)
    table_list = [t for t in (payload.tables or []) if t]
    if not table_list and payload.table:
        table_list = [payload.table]
    if not table_list:
        raise HTTPException(status_code=400, detail="Select at least one table or collection to import.")

    cfg = decrypt_credentials(conn_rec.encrypted_config)
    bridge_id = cfg.get("bridge_id")
    imported_files = []
    if bridge_id:
        os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
        for tbl in table_list:
            try:
                res = await bridge_manager.call_tool(
                    bridge_id,
                    conn_rec.owner_token,
                    "import_table",
                    {
                        "connection_id": connection_id,
                        "table": tbl,
                        "database": payload.database,
                        "schema": payload.schema_name,
                        "max_rows": payload.max_rows or settings.MCP_MAX_IMPORT_ROWS,
                        "return_csv_content": True,
                    },
                    timeout_seconds=60.0,
                )
            except Exception as exc:
                raise HTTPException(status_code=400, detail=redact_secrets(str(exc)))
            csv_text = res.get("csv_content") or ""
            dest_path = os.path.abspath(os.path.join(settings.UPLOAD_DIR, f"bridge_{uuid.uuid4().hex}.csv"))
            with open(dest_path, "w", encoding="utf-8", newline="") as f:
                f.write(csv_text)
            imported_files.append({
                "file_path": dest_path,
                "original_filename": res.get("original_filename") or f"{tbl}.csv",
                "rows_imported": res.get("rows_imported", 0),
                "columns": res.get("columns", []),
                "file_size_bytes": os.path.getsize(dest_path),
            })
    else:
        graph_payload = {
            "connection_id": connection_id,
            "db_type": conn_rec.db_type,
            "database": payload.database,
            "schema": payload.schema_name,
            "tables": table_list,
            "max_rows": payload.max_rows or settings.MCP_MAX_IMPORT_ROWS,
        }
        try:
            try:
                graph_result = await mcp_import_graph.ainvoke(graph_payload)
            except Exception:
                await _ensure_mcp_connected(conn_rec)
                graph_result = await mcp_import_graph.ainvoke(graph_payload)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=redact_secrets(str(exc)))

        imported_files = graph_result.get("imported_files", [])
    if not imported_files:
        raise HTTPException(status_code=500, detail="No datasets were produced during MCP import.")

    session_id = str(uuid.uuid4())
    session_owner_token = conn_rec.owner_token if settings.STRICT_SESSION_AUTH else None
    db_session = AnalysisSession(id=session_id, owner_token=session_owner_token, status="created")
    db.add(db_session)

    dataset_records = []
    total_rows = 0
    for item in imported_files:
        file_path = item.get("file_path")
        if not file_path or not os.path.exists(file_path):
            raise HTTPException(status_code=500, detail="Imported dataset file could not be verified on disk.")
        ds_id = str(uuid.uuid4())
        ds = DatasetMetadata(
            id=ds_id,
            session_id=session_id,
            original_filename=item["original_filename"],
            internal_path=file_path,
            file_size_bytes=item["file_size_bytes"],
            mime_type="text/csv",
        )
        db.add(ds)
        dataset_records.append(
            {
                "dataset_id": ds_id,
                "original_filename": item["original_filename"],
                "rows_imported": item.get("rows_imported", 0),
                "columns": item.get("columns", []),
                "file_size_bytes": item.get("file_size_bytes", 0),
            }
        )
        total_rows += item.get("rows_imported", 0)
        record_dataset_version(db, session_id, file_path, f"mcp_import_{conn_rec.db_type}")

    db.commit()

    record_audit_event(
        db,
        session_id,
        "mcp-connector",
        "import_database_tables",
        "completed",
        details={
            "db_type": conn_rec.db_type,
            "database": payload.database,
            "schema": payload.schema_name,
            "tables": table_list,
            "datasets_count": len(dataset_records),
            "total_rows_imported": total_rows,
        },
    )

    first = dataset_records[0]
    return {
        "session_id": session_id,
        "dataset_id": first["dataset_id"],
        "datasets": dataset_records,
        "status": "imported",
        "original_filename": first["original_filename"],
        "rows_imported": total_rows,
        "columns": first["columns"],
        "file_size_bytes": sum(d["file_size_bytes"] for d in dataset_records),
        "session_token": session_owner_token,
    }


@router.post("/{connection_id}/disconnect")
async def disconnect_database_endpoint(
    connection_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    conn_rec = db.query(DatabaseConnection).filter(DatabaseConnection.id == connection_id).first()
    if not conn_rec:
        raise HTTPException(status_code=404, detail="Database connection not found.")
    provided = extract_session_token(request)
    if not provided or provided != conn_rec.owner_token:
        raise HTTPException(status_code=403, detail="Access denied: invalid or missing connection owner token.")

    try:
        await call_mcp_tool(conn_rec.db_type, "disconnect_database", {"connection_id": connection_id})
    except Exception:
        pass

    conn_rec.encrypted_config = ""
    conn_rec.status = "disconnected"
    conn_rec.updated_at = datetime.now(timezone.utc)
    db.commit()

    return {"disconnected": True, "connection_id": connection_id, "status": "disconnected"}
