import asyncio
import hmac
import secrets
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from fastapi import HTTPException, WebSocket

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

BRIDGE_DEFAULT_TTL_SEC = 900  # 15 minutes
BRIDGE_MAX_SESSIONS = 256


@dataclass
class BridgeSession:
    bridge_id: str
    bridge_token: str
    owner_token: str
    created_at: float
    expires_at: float
    last_heartbeat: Optional[float] = None
    websocket: Optional[WebSocket] = None
    client_label: Optional[str] = None
    pending_futures: Dict[str, asyncio.Future] = field(default_factory=dict)

    @property
    def is_expired(self) -> bool:
        return time.time() > self.expires_at

    @property
    def is_connected(self) -> bool:
        return self.websocket is not None and not self.is_expired


class BridgeManager:
    """Manages short-lived, owner-scoped outbound WebSocket bridge sessions."""

    def __init__(self) -> None:
        self._sessions: Dict[str, BridgeSession] = {}

    def _prune_expired(self) -> None:
        now = time.time()
        expired_ids = [bid for bid, sess in self._sessions.items() if now > sess.expires_at]
        for bid in expired_ids:
            sess = self._sessions.pop(bid, None)
            if sess:
                for fut in sess.pending_futures.values():
                    if not fut.done():
                        fut.set_exception(RuntimeError("Bridge session expired."))
                sess.pending_futures.clear()

    def create_session(self, owner_token: str, ttl_seconds: int = BRIDGE_DEFAULT_TTL_SEC) -> BridgeSession:
        self._prune_expired()
        if len(self._sessions) >= BRIDGE_MAX_SESSIONS:
            oldest_id = min(self._sessions.keys(), key=lambda k: self._sessions[k].created_at)
            self._sessions.pop(oldest_id, None)

        now = time.time()
        sess = BridgeSession(
            bridge_id=str(uuid.uuid4()),
            bridge_token=secrets.token_urlsafe(32),
            owner_token=owner_token,
            created_at=now,
            expires_at=now + max(60, min(int(ttl_seconds), 3600)),
        )
        self._sessions[sess.bridge_id] = sess
        return sess

    def authenticate_token(self, bridge_token: str) -> Optional[BridgeSession]:
        self._prune_expired()
        if not bridge_token:
            return None
        for sess in self._sessions.values():
            if hmac.compare_digest(sess.bridge_token, bridge_token):
                return None if sess.is_expired else sess
        return None

    def get_authorized_session(self, bridge_id: str, owner_token: Optional[str]) -> BridgeSession:
        self._prune_expired()
        sess = self._sessions.get(bridge_id)
        if not sess or sess.is_expired:
            raise HTTPException(status_code=404, detail="Bridge session not found or expired.")
        if not owner_token or not hmac.compare_digest(sess.owner_token, owner_token):
            raise HTTPException(status_code=403, detail="Access denied: invalid bridge owner token.")
        return sess

    def attach_ws(self, bridge_id: str, websocket: WebSocket, client_label: Optional[str] = None) -> None:
        sess = self._sessions.get(bridge_id)
        if sess:
            sess.websocket = websocket
            sess.last_heartbeat = time.time()
            sess.client_label = (client_label or "Local PC Bridge")[:80]

    def detach_ws(self, bridge_id: str) -> None:
        sess = self._sessions.get(bridge_id)
        if sess:
            sess.websocket = None
            for fut in sess.pending_futures.values():
                if not fut.done():
                    fut.set_exception(RuntimeError("Local bridge disconnected."))
            sess.pending_futures.clear()

    def record_heartbeat(self, bridge_id: str) -> None:
        sess = self._sessions.get(bridge_id)
        if sess:
            sess.last_heartbeat = time.time()

    def resolve_response(self, bridge_id: str, request_id: str, payload: Dict[str, Any]) -> None:
        sess = self._sessions.get(bridge_id)
        if not sess:
            return
        fut = sess.pending_futures.pop(request_id, None)
        if fut and not fut.done():
            if payload.get("ok"):
                fut.set_result(payload.get("result") or {})
            else:
                fut.set_exception(RuntimeError(payload.get("error") or "Bridge tool execution failed."))

    async def call_tool(
        self,
        bridge_id: str,
        owner_token: Optional[str],
        tool_name: str,
        arguments: Dict[str, Any],
        timeout_seconds: float = 25.0,
    ) -> Dict[str, Any]:
        if tool_name not in ALLOWED_BRIDGE_TOOLS:
            raise ValueError(f"Tool '{tool_name}' is not permitted over the local bridge.")
        sess = self.get_authorized_session(bridge_id, owner_token)
        if not sess.websocket:
            raise RuntimeError("Local bridge is not connected. Start datalens_bridge.py on your PC and retry.")

        request_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        sess.pending_futures[request_id] = fut

        try:
            await sess.websocket.send_json({
                "type": "tool_request",
                "request_id": request_id,
                "tool_name": tool_name,
                "arguments": arguments,
            })
            return await asyncio.wait_for(fut, timeout=timeout_seconds)
        except asyncio.TimeoutError as exc:
            sess.pending_futures.pop(request_id, None)
            raise RuntimeError(f"Local bridge operation '{tool_name}' timed out after {int(timeout_seconds)}s.") from exc
        except Exception:
            sess.pending_futures.pop(request_id, None)
            raise

    async def disconnect(self, bridge_id: str, owner_token: Optional[str]) -> None:
        sess = self.get_authorized_session(bridge_id, owner_token)
        ws = sess.websocket
        self._sessions.pop(bridge_id, None)
        for fut in sess.pending_futures.values():
            if not fut.done():
                fut.set_exception(RuntimeError("Bridge session disconnected by user."))
        sess.pending_futures.clear()
        if ws is not None:
            try:
                await ws.close(code=1000, reason="Disconnected by user")
            except Exception:
                pass


bridge_manager = BridgeManager()
