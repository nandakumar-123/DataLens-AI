import json
from typing import Any, Dict, List

import anyio
from mcp.client.session import ClientSession
from mcp.server.mcpserver import MCPServer
from mcp.shared.memory import create_client_server_memory_streams

from app.mcp.adapters.registry import SUPPORTED_DB_TYPES
from app.mcp.unified_server import unified_mcp


def get_mcp_server(db_type: str) -> MCPServer:
    key = (db_type or "").lower().strip()
    if key not in SUPPORTED_DB_TYPES:
        raise ValueError(
            f"Unsupported database type '{db_type}'. Expected one of: {', '.join(sorted(SUPPORTED_DB_TYPES))}."
        )
    return unified_mcp


async def list_mcp_tools(db_type: str) -> List[Dict[str, Any]]:
    """Query the MCP server over ClientSession for its exposed tools and schemas."""
    srv = get_mcp_server(db_type)
    result: List[Dict[str, Any]] = []
    async with create_client_server_memory_streams() as (client_streams, server_streams):
        async with anyio.create_task_group() as tg:
            tg.start_soon(
                srv._lowlevel_server.run,
                server_streams[0],
                server_streams[1],
                srv._lowlevel_server.create_initialization_options(),
            )
            async with ClientSession(client_streams[0], client_streams[1]) as session:
                await session.initialize()
                tools_resp = await session.list_tools()
                result = [
                    {
                        "name": t.name,
                        "description": t.description,
                        "inputSchema": getattr(t, "input_schema", getattr(t, "inputSchema", None)),
                    }
                    for t in tools_resp.tools
                ]
            tg.cancel_scope.cancel()
    return result


async def list_mcp_resources(db_type: str) -> List[Dict[str, Any]]:
    """Query the MCP server over ClientSession for its exposed MCP resources."""
    srv = get_mcp_server(db_type)
    result: List[Dict[str, Any]] = []
    async with create_client_server_memory_streams() as (client_streams, server_streams):
        async with anyio.create_task_group() as tg:
            tg.start_soon(
                srv._lowlevel_server.run,
                server_streams[0],
                server_streams[1],
                srv._lowlevel_server.create_initialization_options(),
            )
            async with ClientSession(client_streams[0], client_streams[1]) as session:
                await session.initialize()
                res_resp = await session.list_resources()
                result = [
                    {
                        "uri": str(r.uri),
                        "name": r.name,
                        "description": r.description,
                        "mimeType": getattr(r, "mime_type", getattr(r, "mimeType", None)),
                    }
                    for r in res_resp.resources
                ]
            tg.cancel_scope.cancel()
    return result


async def call_mcp_tool(
    db_type: str,
    tool_name: str,
    arguments: Dict[str, Any],
    timeout_seconds: float = 25.0,
) -> Dict[str, Any]:
    """
    Invoke an MCP database tool using the official MCP ClientSession protocol
    (initialize -> call_tool -> structured result extraction) with bounded timeout.
    """
    srv = get_mcp_server(db_type)
    call_res = None
    try:
        with anyio.fail_after(timeout_seconds):
            async with create_client_server_memory_streams() as (client_streams, server_streams):
                async with anyio.create_task_group() as tg:
                    tg.start_soon(
                        srv._lowlevel_server.run,
                        server_streams[0],
                        server_streams[1],
                        srv._lowlevel_server.create_initialization_options(),
                    )
                    async with ClientSession(client_streams[0], client_streams[1]) as session:
                        await session.initialize()
                        call_res = await session.call_tool(tool_name, arguments)
                    tg.cancel_scope.cancel()
    except TimeoutError as exc:
        raise RuntimeError(f"Database operation '{tool_name}' timed out after {int(timeout_seconds)}s.") from exc

    if call_res is None:
        raise RuntimeError(f"MCP tool '{tool_name}' returned no response.")

    if call_res.is_error:
        err_parts = [
            getattr(block, "text", str(block))
            for block in (call_res.content or [])
        ]
        raise RuntimeError(" ".join(err_parts) or f"MCP tool '{tool_name}' failed.")

    sc = getattr(call_res, "structured_content", getattr(call_res, "structuredContent", None))
    if sc is not None:
        if isinstance(sc, dict) and "result" in sc and len(sc) == 1:
            return sc["result"]
        if isinstance(sc, dict):
            return sc

    for block in call_res.content or []:
        text = getattr(block, "text", None)
        if text:
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return {"result": text}
    return {}
