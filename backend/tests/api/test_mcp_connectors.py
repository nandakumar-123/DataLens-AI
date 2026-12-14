import datetime
import json
from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database.database import SessionLocal
from app.models.dataset import DatabaseConnection
from app.mcp.client_manager import list_mcp_resources, list_mcp_tools
from app.mcp.security import redact_secrets, validate_readonly_sql, validate_safe_host

client = TestClient(app)

EXPECTED_TOOLS = {
    "test_connection",
    "list_databases",
    "list_schemas",
    "list_tables",
    "get_table_schema",
    "preview_table_data",
    "get_table_statistics",
    "execute_readonly_query",
    "import_table",
    "disconnect_database",
}


@pytest.mark.anyio
async def test_mcp_server_exposes_all_ten_tools_and_resources():
    tools = await list_mcp_tools("mysql")
    names = {t["name"] for t in tools}
    assert EXPECTED_TOOLS.issubset(names)

    resources = await list_mcp_resources("mysql")
    uris = {r["uri"] for r in resources}
    assert "datalens://providers" in uris


def test_ssrf_readonly_sql_and_secret_redaction():
    with pytest.raises(ValueError):
        validate_safe_host("169.254.169.254")
    with pytest.raises(ValueError):
        validate_safe_host("metadata.google.internal")
    assert validate_safe_host("localhost") == "localhost"

    for bad_sql in [
        "DROP TABLE users",
        "DELETE FROM orders WHERE id = 1",
        "UPDATE users SET role='admin'",
        "INSERT INTO logs VALUES (1)",
        "SELECT * FROM users; DROP TABLE users",
    ]:
        with pytest.raises(ValueError):
            validate_readonly_sql(bad_sql)

    assert validate_readonly_sql("SELECT id, name FROM users LIMIT 10").startswith("SELECT")

    scrubbed = redact_secrets("Auth failed for mongodb+srv://alice:SuperSecret123@cluster0.net/db", "SuperSecret123")
    assert "SuperSecret123" not in scrubbed
    assert "***" in scrubbed


def _make_fake_mysql_conn():
    conn = MagicMock()
    cur = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    state = {"last_sql": ""}

    def execute_side_effect(sql, params=None):
        state["last_sql"] = sql

    def fetchall_side_effect():
        sql = state["last_sql"]
        if "SHOW DATABASES" in sql:
            return [{"Database": "information_schema"}, {"Database": "sales_db"}]
        if "SHOW FULL TABLES" in sql:
            return [{"Tables_in_sales_db": "orders"}]
        if "information_schema.COLUMNS" in sql:
            return [
                {"COLUMN_NAME": "order_id", "DATA_TYPE": "int", "COLUMN_TYPE": "int", "IS_NULLABLE": "NO", "COLUMN_KEY": "PRI"},
                {"COLUMN_NAME": "amount", "DATA_TYPE": "decimal", "COLUMN_TYPE": "decimal(10,2)", "IS_NULLABLE": "YES", "COLUMN_KEY": ""},
            ]
        if "SELECT * FROM" in sql:
            return [{"order_id": 1, "amount": 99.5}, {"order_id": 2, "amount": 150.0}]
        return []

    def fetchone_side_effect():
        sql = state["last_sql"]
        if "SELECT VERSION()" in sql:
            return {"version": "8.0.36"}
        if "information_schema.TABLES" in sql:
            return {"TABLE_ROWS": 2}
        if "SELECT COUNT(*)" in sql:
            return {"cnt": 2}
        return {}

    cur.execute.side_effect = execute_side_effect
    cur.fetchall.side_effect = fetchall_side_effect
    cur.fetchone.side_effect = fetchone_side_effect
    return conn


@patch("pymysql.connect")
def test_mysql_mcp_full_lifecycle_and_agent_integration(mock_connect):
    mock_connect.return_value = _make_fake_mysql_conn()

    t_res = client.post(
        "/api/connectors/test",
        json={"db_type": "mysql", "host": "localhost", "port": 3306, "username": "reader", "password": "MySecretPassword!"},
    )
    assert t_res.status_code == 200
    assert t_res.json()["connected"] is True

    c_res = client.post(
        "/api/connectors/connect",
        headers={"X-Session-Token": "user-a-token"},
        json={"db_type": "mysql", "host": "localhost", "port": 3306, "username": "reader", "password": "MySecretPassword!"},
    )
    assert c_res.status_code == 200
    cdata = c_res.json()
    cid = cdata["connection_id"]
    assert "MySecretPassword!" not in json.dumps(cdata)

    db = SessionLocal()
    try:
        rec = db.query(DatabaseConnection).filter(DatabaseConnection.id == cid).first()
        assert rec is not None
        assert "MySecretPassword!" not in rec.encrypted_config
    finally:
        db.close()

    assert client.get(f"/api/connectors/{cid}/databases", headers={"X-Session-Token": "user-b-token"}).status_code == 403
    assert client.get(f"/api/connectors/{cid}/databases").status_code == 403

    assert client.get(f"/api/connectors/{cid}/databases", headers={"X-Session-Token": "user-a-token"}).json()["databases"] == ["sales_db"]
    assert client.get(f"/api/connectors/{cid}/tables?database=sales_db", headers={"X-Session-Token": "user-a-token"}).json()["tables"] == ["orders"]
    assert len(client.get(f"/api/connectors/{cid}/schema?database=sales_db&table=orders", headers={"X-Session-Token": "user-a-token"}).json()["columns"]) == 2

    prev = client.get(f"/api/connectors/{cid}/preview?database=sales_db&table=orders&limit=10", headers={"X-Session-Token": "user-a-token"})
    assert prev.status_code == 200
    assert prev.json()["returned_rows"] == 2

    imp = client.post(
        f"/api/connectors/{cid}/import",
        headers={"X-Session-Token": "user-a-token"},
        json={"database": "sales_db", "tables": ["orders"]},
    )
    assert imp.status_code == 200
    assert imp.json()["rows_imported"] == 2
    session_id = imp.json()["session_id"]

    assert client.post(f"/api/analysis/{session_id}/agent-1/profile").status_code == 200
    a3 = client.get(f"/api/analysis/{session_id}/agent-3/validate")
    assert a3.status_code == 200
    assert a3.json()["rows"] == 2

    disc = client.post(f"/api/connectors/{cid}/disconnect", headers={"X-Session-Token": "user-a-token"})
    assert disc.status_code == 200
    assert client.get(f"/api/connectors/{cid}/databases", headers={"X-Session-Token": "user-a-token"}).status_code == 400


@patch("pymysql.connect", side_effect=RuntimeError("Access denied for user with password MySecret123"))
def test_mysql_invalid_credentials_redacts_password(_mock_conn):
    res = client.post(
        "/api/connectors/test",
        json={"db_type": "mysql", "host": "localhost", "port": 3306, "username": "bad", "password": "MySecret123"},
    )
    assert res.status_code == 400
    assert "MySecret123" not in res.json()["detail"]


@patch("psycopg2.connect")
def test_postgres_mcp_connect_browse_and_invalid(mock_pg_connect):
    conn = MagicMock()
    conn.closed = False
    cur = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    last_sql = {"q": ""}
    cur.execute.side_effect = lambda sql, params=None: last_sql.__setitem__("q", sql)

    def fetchall_pg():
        q = last_sql["q"]
        if "pg_database" in q:
            return [("analytics",)]
        if "information_schema.schemata" in q:
            return [("public",)]
        if "information_schema.tables" in q:
            return [("public", "events")]
        if "information_schema.columns" in q:
            return [{"column_name": "id", "data_type": "integer", "is_nullable": "NO"}]
        if "SELECT * FROM" in q:
            return [{"id": 10}, {"id": 20}]
        return []

    cur.fetchone.side_effect = lambda: ("PostgreSQL 16.2",) if "version()" in last_sql["q"] else {"cnt": 2}
    cur.fetchall.side_effect = fetchall_pg
    mock_pg_connect.return_value = conn

    c_res = client.post(
        "/api/connectors/connect",
        headers={"X-Session-Token": "pg-user"},
        json={"db_type": "postgresql", "host": "localhost", "port": 5432, "username": "pg", "password": "pgpass"},
    )
    assert c_res.status_code == 200
    cid = c_res.json()["connection_id"]

    assert client.get(f"/api/connectors/{cid}/databases", headers={"X-Session-Token": "pg-user"}).json()["databases"] == ["analytics"]
    assert client.get(f"/api/connectors/{cid}/tables?database=analytics", headers={"X-Session-Token": "pg-user"}).json()["tables"] == ["events"]
    imp = client.post(f"/api/connectors/{cid}/import", headers={"X-Session-Token": "pg-user"}, json={"database": "analytics", "table": "events"})
    assert imp.status_code == 200
    assert imp.json()["rows_imported"] == 2

    mock_pg_connect.side_effect = RuntimeError("FATAL: password authentication failed for pgpass")
    bad = client.post(
        "/api/connectors/test",
        json={"db_type": "postgresql", "host": "localhost", "port": 5432, "username": "pg", "password": "pgpass"},
    )
    assert bad.status_code == 400
    assert "pgpass" not in bad.json()["detail"]


@patch("pymongo.MongoClient")
def test_mongodb_mcp_uri_schema_preview_import_and_invalid_uri(mock_mongo_cls):
    bad = client.post("/api/connectors/test", json={"db_type": "mongodb", "uri": "http://not-mongo:27017"})
    assert bad.status_code == 400

    mc = MagicMock()
    mc.admin.command.return_value = {"ok": 1}
    mc.server_info.return_value = {"version": "7.0.8"}
    mc.list_database_names.return_value = ["admin", "local", "shop_db"]

    docs = [
        {"_id": "id1", "user": "alice", "spend": 120.5, "created_at": datetime.datetime(2026, 1, 1)},
        {"_id": "id2", "user": "bob", "spend": 85.0, "created_at": datetime.datetime(2026, 1, 2)},
    ]

    mock_coll = MagicMock()
    mock_coll.estimated_document_count.return_value = 2

    find_res = MagicMock()
    find_res.__iter__.return_value = iter(docs)
    find_res.limit.return_value = docs
    find_res.skip.return_value.limit.return_value = docs
    mock_coll.find.side_effect = lambda *args, **kwargs: docs if "limit" in kwargs else find_res

    mock_db = MagicMock()
    mock_db.list_collection_names.return_value = ["customers"]
    mock_db.__getitem__.return_value = mock_coll
    mc.__getitem__.return_value = mock_db
    mock_mongo_cls.return_value = mc

    c_res = client.post(
        "/api/connectors/connect",
        headers={"X-Session-Token": "mongo-user"},
        json={"db_type": "mongodb", "uri": "mongodb://user:pass@localhost:27017"},
    )
    assert c_res.status_code == 200
    cid = c_res.json()["connection_id"]
    assert "pass" not in c_res.json()["display_label"]

    assert client.get(f"/api/connectors/{cid}/databases", headers={"X-Session-Token": "mongo-user"}).json()["databases"] == ["shop_db"]
    assert client.get(f"/api/connectors/{cid}/tables?database=shop_db", headers={"X-Session-Token": "mongo-user"}).json()["tables"] == ["customers"]
    sch = client.get(f"/api/connectors/{cid}/schema?database=shop_db&table=customers", headers={"X-Session-Token": "mongo-user"})
    assert {c["name"] for c in sch.json()["columns"]} == {"_id", "user", "spend", "created_at"}

    imp = client.post(f"/api/connectors/{cid}/import", headers={"X-Session-Token": "mongo-user"}, json={"database": "shop_db", "table": "customers"})
    assert imp.status_code == 200
    assert imp.json()["rows_imported"] == 2
