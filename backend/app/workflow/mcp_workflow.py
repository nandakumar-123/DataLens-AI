import asyncio
from typing import Any, Dict, List, Optional, TypedDict
import polars as pl
from langgraph.graph import END, START, StateGraph

from app.config.config import settings
from app.mcp.client_manager import call_mcp_tool


class MCPImportState(TypedDict, total=False):
    connection_id: str
    db_type: str
    database: Optional[str]
    schema: Optional[str]
    tables: List[str]
    max_rows: Optional[int]
    table_metadata: List[Dict[str, Any]]
    imported_files: List[Dict[str, Any]]
    errors: List[str]


async def _node_fetch_metadata(state: MCPImportState) -> MCPImportState:
    """LangGraph node 1: gather table schema & statistics concurrently (bounded semaphore)."""
    tables = state.get("tables", [])
    sem = asyncio.Semaphore(4)

    async def _one_meta(tbl: str) -> Dict[str, Any]:
        async with sem:
            return await call_mcp_tool(
                state["db_type"],
                "get_table_statistics",
                {
                    "connection_id": state["connection_id"],
                    "table": tbl,
                    "database": state.get("database"),
                    "schema": state.get("schema"),
                },
            )

    meta = list(await asyncio.gather(*(_one_meta(tbl) for tbl in tables)))
    return {"table_metadata": meta}


async def _node_import_via_polars(state: MCPImportState) -> MCPImportState:
    """LangGraph node 2: invoke MCP import_table concurrently via Polars without double CSV disk reads."""
    tables = state.get("tables", [])
    sem = asyncio.Semaphore(4)

    async def _one_import(tbl: str) -> Dict[str, Any]:
        async with sem:
            res = await call_mcp_tool(
                state["db_type"],
                "import_table",
                {
                    "connection_id": state["connection_id"],
                    "table": tbl,
                    "database": state.get("database"),
                    "schema": state.get("schema"),
                    "output_dir": settings.UPLOAD_DIR,
                    "max_rows": state.get("max_rows") or settings.MCP_MAX_IMPORT_ROWS,
                },
                timeout_seconds=90.0,
            )
            if "null_counts" not in res or "validated_rows" not in res:
                df = await asyncio.to_thread(pl.read_csv, res["file_path"], infer_schema_length=1000)
                res["validated_rows"] = df.height
                res["validated_columns"] = df.columns
                res["null_counts"] = {col: int(df[col].null_count()) for col in df.columns}
            return res

    imported = list(await asyncio.gather(*(_one_import(tbl) for tbl in tables)))
    return {"imported_files": imported}


def build_mcp_import_graph():
    builder = StateGraph(MCPImportState)
    builder.add_node("fetch_metadata", _node_fetch_metadata)
    builder.add_node("import_via_polars", _node_import_via_polars)
    builder.add_edge(START, "fetch_metadata")
    builder.add_edge("fetch_metadata", "import_via_polars")
    builder.add_edge("import_via_polars", END)
    return builder.compile()


mcp_import_graph = build_mcp_import_graph()
