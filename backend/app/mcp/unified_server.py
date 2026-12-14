from collections import OrderedDict
import json
import threading
import time
import uuid
from typing import Any, Dict, Optional, Tuple

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from app.mcp.adapters.base import BaseDatabaseAdapter
from app.mcp.adapters.registry import PROVIDER_CATALOG, create_adapter
from app.mcp.security import redact_secrets

unified_mcp = MCPServer("datalens-database-mcp")


class _BoundedAdapterPool:
    """Thread-safe LRU + idle-TTL registry so 10k concurrent users cannot leak sockets/FDs."""

    def __init__(self, max_size: int = 512, ttl_seconds: float = 900.0):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self._lock = threading.RLock()
        self._items: "OrderedDict[str, Tuple[BaseDatabaseAdapter, float]]" = OrderedDict()

    def _evict_expired_locked(self, now: float) -> None:
        expired_keys = [k for k, (_, ts) in self._items.items() if (now - ts) > self.ttl_seconds]
        for k in expired_keys:
            adapter, _ = self._items.pop(k)
            try:
                adapter.close()
            except Exception:
                pass

    def get(self, connection_id: str) -> Optional[BaseDatabaseAdapter]:
        now = time.monotonic()
        with self._lock:
            self._evict_expired_locked(now)
            entry = self._items.get(connection_id)
            if entry is None:
                return None
            adapter, _ = entry
            self._items.move_to_end(connection_id)
            self._items[connection_id] = (adapter, now)
            return adapter

    def has(self, connection_id: str) -> bool:
        return self.get(connection_id) is not None

    def put(self, connection_id: str, adapter: BaseDatabaseAdapter) -> None:
        now = time.monotonic()
        with self._lock:
            self._evict_expired_locked(now)
            old = self._items.pop(connection_id, None)
            if old is not None:
                try:
                    old[0].close()
                except Exception:
                    pass
            while len(self._items) >= self.max_size:
                _, (evicted, _) = self._items.popitem(last=False)
                try:
                    evicted.close()
                except Exception:
                    pass
            self._items[connection_id] = (adapter, now)

    def pop(self, connection_id: str) -> Optional[BaseDatabaseAdapter]:
        with self._lock:
            entry = self._items.pop(connection_id, None)
            return entry[0] if entry else None


class _MetadataCache:
    """Short-lived 15s TTL cache for database/schema/table metadata per connection."""

    def __init__(self, max_size: int = 2048, ttl_seconds: float = 15.0):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._cache: "OrderedDict[Tuple[Any, ...], Tuple[Any, float]]" = OrderedDict()

    def get(self, key: Tuple[Any, ...]) -> Optional[Any]:
        now = time.monotonic()
        with self._lock:
            item = self._cache.get(key)
            if item is None:
                return None
            val, ts = item
            if (now - ts) > self.ttl_seconds:
                self._cache.pop(key, None)
                return None
            self._cache.move_to_end(key)
            return val

    def set(self, key: Tuple[Any, ...], value: Any) -> None:
        now = time.monotonic()
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            self._cache[key] = (value, now)
            while len(self._cache) >= self.max_size:
                self._cache.popitem(last=False)

    def invalidate_connection(self, connection_id: str) -> None:
        with self._lock:
            keys = [k for k in self._cache.keys() if k and k[0] == connection_id]
            for k in keys:
                self._cache.pop(k, None)


_ACTIVE_ADAPTERS = _BoundedAdapterPool(max_size=512, ttl_seconds=900.0)
_META_CACHE = _MetadataCache(max_size=2048, ttl_seconds=15.0)


def is_adapter_active(connection_id: str) -> bool:
    return _ACTIVE_ADAPTERS.has(connection_id)


def _require_adapter(connection_id: str) -> BaseDatabaseAdapter:
    adapter = _ACTIVE_ADAPTERS.get(connection_id)
    if adapter is None:
        raise ToolError("Connection is not active or has been disconnected.")
    return adapter


@unified_mcp.resource("datalens://providers")
def get_providers_resource() -> str:
    """MCP Resource exposing metadata for all 11 supported database connectors."""
    return json.dumps({"providers": PROVIDER_CATALOG})


@unified_mcp.resource("datalens://connection/{connection_id}/status")
def get_connection_status_resource(connection_id: str) -> str:
    """MCP Resource exposing safe connection status without secrets."""
    adapter = _ACTIVE_ADAPTERS.get(connection_id)
    if not adapter:
        return json.dumps({"connection_id": connection_id, "status": "disconnected"})
    return json.dumps({
        "connection_id": connection_id,
        "db_type": adapter.db_type,
        "status": "connected",
    })


@unified_mcp.tool()
async def test_connection(
    db_type: str,
    host: Optional[str] = None,
    port: Optional[int] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    database: Optional[str] = None,
    uri: Optional[str] = None,
    file_path: Optional[str] = None,
    auth_mode: Optional[str] = None,
    sslmode: Optional[str] = None,
    use_ssl: bool = False,
    db: Optional[int] = None,
) -> Dict[str, Any]:
    """Validate database credentials and connectivity off the event loop without persisting state."""
    def _run():
        adapter = create_adapter(db_type)
        cfg = {
            "host": host,
            "port": port,
            "username": username,
            "password": password,
            "database": database,
            "uri": uri,
            "file_path": file_path,
            "auth_mode": auth_mode,
            "sslmode": sslmode,
            "use_ssl": use_ssl,
            "db": db,
        }
        try:
            return adapter.connect(cfg)
        except Exception as exc:
            raise ToolError(redact_secrets(str(exc), password)) from exc
        finally:
            adapter.close()

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def connect_database(
    db_type: str,
    host: Optional[str] = None,
    port: Optional[int] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    database: Optional[str] = None,
    uri: Optional[str] = None,
    file_path: Optional[str] = None,
    auth_mode: Optional[str] = None,
    sslmode: Optional[str] = None,
    use_ssl: bool = False,
    db: Optional[int] = None,
    connection_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Establish and retain a read-only adapter connection under connection_id."""
    def _run():
        adapter = create_adapter(db_type)
        cfg = {
            "host": host,
            "port": port,
            "username": username,
            "password": password,
            "database": database,
            "uri": uri,
            "file_path": file_path,
            "auth_mode": auth_mode,
            "sslmode": sslmode,
            "use_ssl": use_ssl,
            "db": db,
        }
        try:
            res = adapter.connect(cfg)
            cid = connection_id or f"{db_type}_{uuid.uuid4().hex[:16]}"
            _ACTIVE_ADAPTERS.put(cid, adapter)
            _META_CACHE.invalidate_connection(cid)
            res["connection_id"] = cid
            return res
        except Exception as exc:
            adapter.close()
            raise ToolError(redact_secrets(str(exc), password)) from exc

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def list_databases(connection_id: str) -> Dict[str, Any]:
    """List accessible databases for an active connection (cached 15s)."""
    cache_key = (connection_id, "databases")
    cached = _META_CACHE.get(cache_key)
    if cached is not None:
        return cached

    def _run():
        adapter = _require_adapter(connection_id)
        try:
            res = {"databases": adapter.list_databases()}
            _META_CACHE.set(cache_key, res)
            return res
        except Exception as exc:
            raise ToolError(redact_secrets(str(exc))) from exc

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def list_schemas(connection_id: str, database: Optional[str] = None) -> Dict[str, Any]:
    """List schemas or key-groups for the selected database (cached 15s)."""
    cache_key = (connection_id, "schemas", database or "")
    cached = _META_CACHE.get(cache_key)
    if cached is not None:
        return cached

    def _run():
        adapter = _require_adapter(connection_id)
        try:
            res = {"database": database, "schemas": adapter.list_schemas(database=database)}
            _META_CACHE.set(cache_key, res)
            return res
        except Exception as exc:
            raise ToolError(redact_secrets(str(exc))) from exc

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def list_tables(
    connection_id: str,
    database: Optional[str] = None,
    schema: Optional[str] = None,
) -> Dict[str, Any]:
    """List tables, views, collections, or Redis keys (cached 15s)."""
    cache_key = (connection_id, "tables", database or "", schema or "")
    cached = _META_CACHE.get(cache_key)
    if cached is not None:
        return cached

    def _run():
        adapter = _require_adapter(connection_id)
        try:
            res = {
                "database": database,
                "schema": schema,
                "tables": adapter.list_tables(database=database, schema=schema),
            }
            _META_CACHE.set(cache_key, res)
            return res
        except Exception as exc:
            raise ToolError(redact_secrets(str(exc))) from exc

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def get_table_schema(
    connection_id: str,
    table: str,
    database: Optional[str] = None,
    schema: Optional[str] = None,
) -> Dict[str, Any]:
    """Retrieve column/field names, data types, and metadata (cached 15s)."""
    cache_key = (connection_id, "table_schema", database or "", schema or "", table)
    cached = _META_CACHE.get(cache_key)
    if cached is not None:
        return cached

    def _run():
        adapter = _require_adapter(connection_id)
        try:
            res = adapter.get_table_schema(table=table, database=database, schema=schema)
            _META_CACHE.set(cache_key, res)
            return res
        except Exception as exc:
            raise ToolError(redact_secrets(str(exc))) from exc

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def preview_table_data(
    connection_id: str,
    table: str,
    database: Optional[str] = None,
    schema: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
) -> Dict[str, Any]:
    """Preview bounded rows/documents off the event loop."""
    def _run():
        adapter = _require_adapter(connection_id)
        try:
            return adapter.preview_table_data(
                table=table, database=database, schema=schema, limit=limit, offset=offset
            )
        except Exception as exc:
            raise ToolError(redact_secrets(str(exc))) from exc

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def get_table_statistics(
    connection_id: str,
    table: str,
    database: Optional[str] = None,
    schema: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute safe row count and schema statistics off the event loop."""
    def _run():
        adapter = _require_adapter(connection_id)
        try:
            return adapter.get_table_statistics(table=table, database=database, schema=schema)
        except Exception as exc:
            raise ToolError(redact_secrets(str(exc))) from exc

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def execute_readonly_query(
    connection_id: str,
    query: str,
    database: Optional[str] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    """Execute a strictly validated read-only query off the event loop."""
    def _run():
        adapter = _require_adapter(connection_id)
        try:
            return adapter.execute_readonly_query(query=query, database=database, limit=limit)
        except Exception as exc:
            raise ToolError(redact_secrets(str(exc))) from exc

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def import_table(
    connection_id: str,
    table: str,
    database: Optional[str] = None,
    schema: Optional[str] = None,
    output_dir: Optional[str] = None,
    max_rows: Optional[int] = None,
) -> Dict[str, Any]:
    """Import a table/collection via Polars off the event loop."""
    def _run():
        adapter = _require_adapter(connection_id)
        try:
            return adapter.import_table(
                table=table,
                database=database,
                schema=schema,
                output_dir=output_dir,
                max_rows=max_rows,
            )
        except Exception as exc:
            raise ToolError(redact_secrets(str(exc))) from exc

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def validate_dataset_file(file_path: str, original_filename: Optional[str] = None) -> Dict[str, Any]:
    """Run the 8-point File Upload Validation & Warning Checklist on a local dataset file."""
    import os
    from app.tools.file_validation import validate_dataset_bytes

    def _run():
        if not file_path or not os.path.isfile(file_path):
            raise ToolError(f"File not found: {file_path}")
        with open(file_path, "rb") as f:
            content = f.read()
        report, _ = validate_dataset_bytes(content, original_filename or os.path.basename(file_path))
        return report

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def analyze_data_quality_intelligence(file_path: str, original_filename: Optional[str] = None) -> Dict[str, Any]:
    """Run 5-dimension Data Quality Intelligence and semantic type inference on a dataset file."""
    import os
    from app.tools.file_validation import load_tabular_file
    from app.tools.quality import analyze_quality

    def _run():
        if not file_path or not os.path.isfile(file_path):
            raise ToolError(f"File not found: {file_path}")
        df = load_tabular_file(file_path, original_filename=original_filename)
        return analyze_quality(df)

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def discover_anomalies_and_patterns_tool(
    file_path: str,
    target_col: Optional[str] = None,
    original_filename: Optional[str] = None,
) -> Dict[str, Any]:
    """Run Isolation Forest multivariate anomaly discovery, subgroup rules, and trend checks."""
    import os
    from app.tools.file_validation import load_tabular_file
    from app.tools.discovery import discover_anomalies_and_patterns

    def _run():
        if not file_path or not os.path.isfile(file_path):
            raise ToolError(f"File not found: {file_path}")
        df = load_tabular_file(file_path, original_filename=original_filename)
        return discover_anomalies_and_patterns(df, target_col=target_col)

    return await anyio.to_thread.run_sync(_run)


@unified_mcp.tool()
async def disconnect_database(connection_id: str) -> Dict[str, Any]:
    """Close an active database connection and release server-side resources."""
    def _run():
        _META_CACHE.invalidate_connection(connection_id)
        adapter = _ACTIVE_ADAPTERS.pop(connection_id)
        if adapter is not None:
            adapter.close()
        return {"disconnected": True, "connection_id": connection_id}

    return await anyio.to_thread.run_sync(_run)


if __name__ == "__main__":
    unified_mcp.run()
