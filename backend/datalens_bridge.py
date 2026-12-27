"""
DataLens AI — Local Database Bridge Agent

Runs on the user's own computer and opens an authenticated outbound WebSocket
connection to the hosted DataLens AI backend (e.g. Render) so local databases
(MySQL, PostgreSQL, MariaDB, MongoDB, Redis, ClickHouse, SQLite, DuckDB) can be
queried in read-only mode without opening inbound firewall ports.

Usage:
  python datalens_bridge.py --server https://datalens-ai-api-main.onrender.com --token <BRIDGE_TOKEN>
"""

import argparse
import asyncio
import json
import os
import platform
import sys
import tempfile
from typing import Any, Dict
from urllib.parse import quote, urlparse

# Ensure the project root containing the `app` package is on sys.path, whether
# this script lives in `backend/` (zip root) or inside the `app/` package dir.
_HERE = os.path.dirname(os.path.abspath(__file__))
_PARENT = os.path.dirname(_HERE)
for _candidate in (_HERE, _PARENT):
    if os.path.isdir(os.path.join(_candidate, "app")):
        if _candidate != _HERE:
            # Remove script dir (e.g. `app/`) so subpackages like `app/mcp/`
            # do not shadow third-party packages like `mcp`.
            sys.path[:] = [p for p in sys.path if os.path.abspath(p or os.getcwd()) != _HERE]
        if _candidate not in sys.path:
            sys.path.insert(0, _candidate)
        break
else:
    if _HERE not in sys.path:
        sys.path.insert(0, _HERE)

import websockets  # noqa: E402
from app.mcp.adapters.registry import create_adapter  # noqa: E402
from app.mcp.security import redact_secrets  # noqa: E402

ALLOWED_BRIDGE_TOOLS = frozenset({
    "test_connection",
    "connect_database",
    "list_databases",
    "list_schemas",
    "list_tables",
    "get_table_schema",
    "preview_table_data",
    "get_table_statistics",
    "execute_readonly_query",
    "import_table",
    "disconnect_database",
})

_LOCAL_ADAPTERS: Dict[str, Any] = {}


def _build_ws_url(server_url: str, token: str, label: str) -> str:
    clean = server_url.strip().rstrip("/")
    if clean.endswith("/api"):
        clean = clean[:-4]
    parsed = urlparse(clean)
    scheme = "wss" if parsed.scheme == "https" else "ws"
    netloc = parsed.netloc or parsed.path
    return f"{scheme}://{netloc}/api/connectors/bridge/ws?token={quote(token)}&label={quote(label)}"


def _execute_bridge_tool(tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if tool_name not in ALLOWED_BRIDGE_TOOLS:
        raise ValueError(f"Tool '{tool_name}' is not permitted by local bridge policy.")

    if tool_name == "test_connection":
        adapter = create_adapter(args["db_type"])
        try:
            return adapter.connect(args)
        finally:
            adapter.close()

    if tool_name == "connect_database":
        cid = args.get("connection_id") or "local_conn"
        old = _LOCAL_ADAPTERS.pop(cid, None)
        if old is not None:
            try:
                old.close()
            except Exception:
                pass
        adapter = create_adapter(args["db_type"])
        try:
            res = adapter.connect(args)
            _LOCAL_ADAPTERS[cid] = adapter
            res["connection_id"] = cid
            return res
        except Exception:
            adapter.close()
            raise

    cid = args.get("connection_id") or ""
    if tool_name == "disconnect_database":
        adapter = _LOCAL_ADAPTERS.pop(cid, None)
        if adapter is not None:
            adapter.close()
        return {"disconnected": True, "connection_id": cid}

    adapter = _LOCAL_ADAPTERS.get(cid)
    if adapter is None:
        raise ValueError("Local bridge connection is not active. Please reconnect.")

    if tool_name == "list_databases":
        return {"databases": adapter.list_databases()}
    if tool_name == "list_schemas":
        return {"database": args.get("database"), "schemas": adapter.list_schemas(database=args.get("database"))}
    if tool_name == "list_tables":
        return {
            "database": args.get("database"),
            "schema": args.get("schema"),
            "tables": adapter.list_tables(database=args.get("database"), schema=args.get("schema")),
        }
    if tool_name == "get_table_schema":
        return adapter.get_table_schema(
            table=args["table"], database=args.get("database"), schema=args.get("schema")
        )
    if tool_name == "preview_table_data":
        return adapter.preview_table_data(
            table=args["table"],
            database=args.get("database"),
            schema=args.get("schema"),
            limit=args.get("limit", 100),
            offset=args.get("offset", 0),
        )
    if tool_name == "get_table_statistics":
        return adapter.get_table_statistics(
            table=args["table"], database=args.get("database"), schema=args.get("schema")
        )
    if tool_name == "execute_readonly_query":
        return adapter.execute_readonly_query(
            query=args["query"], database=args.get("database"), limit=args.get("limit", 100)
        )
    if tool_name == "import_table":
        with tempfile.TemporaryDirectory() as tmpdir:
            res = adapter.import_table(
                table=args["table"],
                database=args.get("database"),
                schema=args.get("schema"),
                output_dir=tmpdir,
                max_rows=args.get("max_rows"),
            )
            file_path = res.get("file_path")
            if args.get("return_csv_content") and file_path and os.path.exists(file_path):
                with open(file_path, "r", encoding="utf-8") as f:
                    res["csv_content"] = f.read()
                res.pop("file_path", None)
            return res

    raise ValueError(f"Unhandled bridge tool '{tool_name}'.")


async def run_bridge(server_url: str, token: str, label: str) -> None:
    ws_url = _build_ws_url(server_url, token, label)
    backoff = 2
    for attempt in range(1, 6):
        print(f"[DataLens Bridge] Connecting outbound to {server_url} as '{label}' (attempt {attempt})...")
        try:
            async with websockets.connect(ws_url, max_size=32 * 1024 * 1024, ping_interval=None) as ws:
                backoff = 2
                print("[DataLens Bridge] Connected! Keep this window open while analyzing local databases.")

                async def _heartbeat():
                    while True:
                        await asyncio.sleep(20)
                        await ws.send(json.dumps({"type": "ping"}))

                hb_task = asyncio.create_task(_heartbeat())
                try:
                    async for raw in ws:
                        msg = json.loads(raw)
                        mtype = msg.get("type")
                        if mtype == "pong":
                            continue
                        if mtype == "tool_request":
                            req_id = msg.get("request_id")
                            tool_name = msg.get("tool_name", "")
                            args = msg.get("arguments") or {}
                            try:
                                result = await asyncio.to_thread(_execute_bridge_tool, tool_name, args)
                                await ws.send(json.dumps({
                                    "type": "tool_response",
                                    "request_id": req_id,
                                    "ok": True,
                                    "result": result,
                                }))
                            except Exception as exc:
                                await ws.send(json.dumps({
                                    "type": "tool_response",
                                    "request_id": req_id,
                                    "ok": False,
                                    "error": redact_secrets(str(exc), args.get("password")),
                                }))
                finally:
                    hb_task.cancel()
                    for adapter in _LOCAL_ADAPTERS.values():
                        try:
                            adapter.close()
                        except Exception:
                            pass
                    _LOCAL_ADAPTERS.clear()
                return
        except websockets.exceptions.InvalidStatus as exc:
            raise RuntimeError(f"Bridge authentication rejected by server: {exc}") from exc
        except (OSError, websockets.exceptions.WebSocketException) as exc:
            if attempt >= 5:
                raise RuntimeError(f"Bridge connection lost after {attempt} attempts: {exc}") from exc
            print(f"[DataLens Bridge] Temporary disconnect ({exc}). Reconnecting in {backoff}s...")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 16)


def main() -> None:
    parser = argparse.ArgumentParser(description="DataLens AI Local Database Bridge")
    parser.add_argument("--server", required=True, help="Hosted backend URL (e.g. https://datalens-ai-api-main.onrender.com)")
    parser.add_argument("--token", required=True, help="Short-lived bridge token from DataLens AI UI")
    parser.add_argument("--label", default=platform.node() or "Local PC", help="Friendly label for this machine")
    args = parser.parse_args()

    try:
        asyncio.run(run_bridge(args.server, args.token, args.label))
    except KeyboardInterrupt:
        print("\n[DataLens Bridge] Stopped by user.")
    except Exception as exc:
        print(f"[DataLens Bridge] Disconnected: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
