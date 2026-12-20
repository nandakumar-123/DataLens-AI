import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.mcp.bridge import bridge_manager
from datalens_bridge import ALLOWED_BRIDGE_TOOLS, _execute_bridge_tool

client = TestClient(app)


def test_bridge_session_auth_and_expiration():
    r = client.post("/api/connectors/bridge/session", headers={"X-Session-Token": "bridge-owner-1"})
    assert r.status_code == 200
    data = r.json()
    bid = data["bridge_id"]
    owner = data["owner_token"]
    assert owner == "bridge-owner-1"
    assert len(data["bridge_token"]) >= 32

    # Wrong owner token rejected
    r_bad = client.get(f"/api/connectors/bridge/{bid}/status", headers={"X-Session-Token": "wrong-token"})
    assert r_bad.status_code == 403

    # Valid owner token succeeds
    r_ok = client.get(f"/api/connectors/bridge/{bid}/status", headers={"X-Session-Token": owner})
    assert r_ok.status_code == 200
    assert r_ok.json()["connected"] is False

    # Expired session rejected
    sess = bridge_manager.get_authorized_session(bid, owner)
    sess.expires_at = time.time() - 5
    r_exp = client.get(f"/api/connectors/bridge/{bid}/status", headers={"X-Session-Token": owner})
    assert r_exp.status_code == 404


def test_bridge_websocket_rejects_invalid_token():
    with pytest.raises(Exception):
        with client.websocket_connect("/api/connectors/bridge/ws?token=invalid-token"):
            pass


def test_bridge_websocket_heartbeat_and_disallowed_tool():
    r = client.post("/api/connectors/bridge/session", headers={"X-Session-Token": "hb-owner"})
    assert r.status_code == 200
    bid = r.json()["bridge_id"]
    btok = r.json()["bridge_token"]
    owner = r.json()["owner_token"]

    with client.websocket_connect(f"/api/connectors/bridge/ws?token={btok}&label=TestPC") as ws:
        st = client.get(f"/api/connectors/bridge/{bid}/status", headers={"X-Session-Token": owner}).json()
        assert st["connected"] is True
        assert st["client_label"] == "TestPC"

        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong == {"type": "pong"}

    # Disallowed arbitrary tool execution is blocked
    assert "os.system" not in ALLOWED_BRIDGE_TOOLS
    with pytest.raises(ValueError, match="not permitted"):
        _execute_bridge_tool("os.system", {"cmd": "whoami"})

    # Disconnect endpoint cleans up session
    r_disc = client.post(f"/api/connectors/bridge/{bid}/disconnect", headers={"X-Session-Token": owner})
    assert r_disc.status_code == 200
    assert client.get(f"/api/connectors/bridge/{bid}/status", headers={"X-Session-Token": owner}).status_code == 404


def test_bridge_local_tool_execution_against_real_sqlite(tmp_path):
    db_file = tmp_path / "local_bridge_test.db"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE sales (id INTEGER PRIMARY KEY, region TEXT, revenue REAL)")
    conn.execute("INSERT INTO sales VALUES (1, 'North', 120.5), (2, 'South', 89.0)")
    conn.commit()
    conn.close()

    # Test connection
    t = _execute_bridge_tool("test_connection", {"db_type": "sqlite", "file_path": str(db_file)})
    assert t["connected"] is True

    # Connect, list tables, preview, query, import CSV content, disconnect
    c = _execute_bridge_tool(
        "connect_database",
        {"connection_id": "c_local_1", "db_type": "sqlite", "file_path": str(db_file)},
    )
    assert c["connected"] is True
    assert _execute_bridge_tool("list_tables", {"connection_id": "c_local_1"})["tables"] == ["sales"]

    prev = _execute_bridge_tool("preview_table_data", {"connection_id": "c_local_1", "table": "sales"})
    assert prev["total_rows"] == 2

    q = _execute_bridge_tool(
        "execute_readonly_query",
        {"connection_id": "c_local_1", "query": "SELECT region, revenue FROM sales ORDER BY id"},
    )
    assert q["returned_rows"] == 2

    imp = _execute_bridge_tool(
        "import_table",
        {"connection_id": "c_local_1", "table": "sales", "return_csv_content": True},
    )
    assert imp["rows_imported"] == 2
    assert "North" in imp["csv_content"]

    disc = _execute_bridge_tool("disconnect_database", {"connection_id": "c_local_1"})
    assert disc["disconnected"] is True
