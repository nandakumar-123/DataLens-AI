import sqlite3
from unittest.mock import MagicMock, patch
import duckdb
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_providers_catalog_lists_all_eleven_databases():
    res = client.get("/api/connectors/providers")
    assert res.status_code == 200
    ids = {p["id"] for p in res.json()["providers"]}
    assert ids == {
        "mysql",
        "postgresql",
        "sqlite",
        "mssql",
        "mariadb",
        "mongodb",
        "redis",
        "clickhouse",
        "duckdb",
        "supabase",
        "neon",
    }


def test_sqlite_real_file_upload_browse_query_multi_import_and_agent1(tmp_path):
    db_file = tmp_path / "shop.db"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE customers (customer_id INTEGER PRIMARY KEY, name TEXT, city TEXT)")
    conn.execute("INSERT INTO customers VALUES (1, 'Alice', 'NYC'), (2, 'Bob', 'LA'), (3, 'Cara', 'SF')")
    conn.execute("CREATE TABLE orders (order_id INTEGER PRIMARY KEY, customer_id INTEGER, amount REAL)")
    conn.execute("INSERT INTO orders VALUES (101, 1, 50.0), (102, 2, 75.5), (103, 1, 20.0)")
    conn.commit()
    conn.close()

    # Upload SQLite file via API
    with open(db_file, "rb") as f:
        up = client.post("/api/connectors/upload-sqlite", files={"file": ("shop.db", f, "application/octet-stream")})
    assert up.status_code == 200
    uploaded_path = up.json()["file_path"]

    # Test connection
    t = client.post("/api/connectors/test", json={"db_type": "sqlite", "file_path": uploaded_path})
    assert t.status_code == 200
    assert t.json()["connected"] is True

    # Connect
    c = client.post(
        "/api/connectors/connect",
        headers={"X-Session-Token": "sqlite-owner"},
        json={"db_type": "sqlite", "file_path": uploaded_path},
    )
    assert c.status_code == 200
    cid = c.json()["connection_id"]

    # Browse DB -> Schema -> Tables
    dbs = client.get(f"/api/connectors/{cid}/databases", headers={"X-Session-Token": "sqlite-owner"}).json()["databases"]
    assert len(dbs) == 1
    assert client.get(f"/api/connectors/{cid}/schemas?database={dbs[0]}", headers={"X-Session-Token": "sqlite-owner"}).json()["schemas"] == ["main"]
    tbls = client.get(f"/api/connectors/{cid}/tables?database={dbs[0]}", headers={"X-Session-Token": "sqlite-owner"}).json()["tables"]
    assert set(tbls) == {"customers", "orders"}

    # Schema, Preview, Statistics
    sch = client.get(f"/api/connectors/{cid}/schema?database={dbs[0]}&table=orders", headers={"X-Session-Token": "sqlite-owner"}).json()
    assert [col["name"] for col in sch["columns"]] == ["order_id", "customer_id", "amount"]

    prev = client.get(f"/api/connectors/{cid}/preview?database={dbs[0]}&table=orders&limit=100", headers={"X-Session-Token": "sqlite-owner"}).json()
    assert prev["total_rows"] == 3
    assert prev["returned_rows"] == 3

    stats = client.get(f"/api/connectors/{cid}/statistics?database={dbs[0]}&table=orders", headers={"X-Session-Token": "sqlite-owner"}).json()
    assert stats["total_rows"] == 3
    assert stats["column_count"] == 3

    # Read-only query works & destructive query is blocked
    ok_q = client.post(
        f"/api/connectors/{cid}/query",
        headers={"X-Session-Token": "sqlite-owner"},
        json={"query": "SELECT customer_id, SUM(amount) AS total FROM orders GROUP BY customer_id"},
    )
    assert ok_q.status_code == 200
    assert ok_q.json()["returned_rows"] == 2

    bad_q = client.post(
        f"/api/connectors/{cid}/query",
        headers={"X-Session-Token": "sqlite-owner"},
        json={"query": "DROP TABLE orders"},
    )
    assert bad_q.status_code == 400

    # Multi-table import via LangGraph + Polars -> Agent 1 profiling
    imp = client.post(
        f"/api/connectors/{cid}/import",
        headers={"X-Session-Token": "sqlite-owner"},
        json={"database": dbs[0], "tables": ["customers", "orders"]},
    )
    assert imp.status_code == 200
    imp_json = imp.json()
    assert len(imp_json["datasets"]) == 2
    assert imp_json["rows_imported"] == 6

    session_id = imp_json["session_id"]
    a1 = client.post(f"/api/analysis/{session_id}/agent-1/profile")
    assert a1.status_code == 200
    assert len(a1.json()["profiles"]) == 2

    # Disconnect
    assert client.post(f"/api/connectors/{cid}/disconnect", headers={"X-Session-Token": "sqlite-owner"}).status_code == 200


def test_duckdb_real_file_and_memory_lifecycle(tmp_path):
    duck_file = tmp_path / "metrics.duckdb"
    dconn = duckdb.connect(str(duck_file))
    dconn.execute("CREATE TABLE events (id INTEGER, metric VARCHAR, val DOUBLE)")
    dconn.execute("INSERT INTO events VALUES (1, 'cpu', 42.5), (2, 'mem', 68.1)")
    dconn.close()

    # Connect to local .duckdb file
    c = client.post(
        "/api/connectors/connect",
        headers={"X-Session-Token": "duck-user"},
        json={"db_type": "duckdb", "file_path": str(duck_file)},
    )
    assert c.status_code == 200
    cid = c.json()["connection_id"]

    tbls = client.get(f"/api/connectors/{cid}/tables?database=metrics", headers={"X-Session-Token": "duck-user"}).json()["tables"]
    assert "events" in tbls

    prev = client.get(f"/api/connectors/{cid}/preview?database=metrics&table=events", headers={"X-Session-Token": "duck-user"}).json()
    assert prev["total_rows"] == 2

    imp = client.post(
        f"/api/connectors/{cid}/import",
        headers={"X-Session-Token": "duck-user"},
        json={"database": "metrics", "table": "events"},
    )
    assert imp.status_code == 200
    assert imp.json()["rows_imported"] == 2
    assert client.post(f"/api/connectors/{cid}/disconnect", headers={"X-Session-Token": "duck-user"}).status_code == 200

    # Also verify :memory: test connection
    mem = client.post("/api/connectors/test", json={"db_type": "duckdb", "file_path": ":memory:"})
    assert mem.status_code == 200


@patch("pymysql.connect")
def test_mariadb_connector(mock_mysql):
    conn = MagicMock()
    cur = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    state = {"sql": ""}
    cur.execute.side_effect = lambda s, p=None: state.__setitem__("sql", s)
    cur.fetchone.side_effect = lambda: {"version": "11.3.2-MariaDB"} if "VERSION" in state["sql"] else {"cnt": 1}
    cur.fetchall.side_effect = lambda: (
        [{"Database": "app_db"}] if "SHOW DATABASES" in state["sql"]
        else [{"Tables_in_app_db": "items"}] if "SHOW FULL TABLES" in state["sql"]
        else [{"COLUMN_NAME": "id", "DATA_TYPE": "int", "COLUMN_TYPE": "int", "IS_NULLABLE": "NO", "COLUMN_KEY": "PRI"}] if "COLUMNS" in state["sql"]
        else [{"id": 1}]
    )
    mock_mysql.return_value = conn

    c = client.post(
        "/api/connectors/connect",
        headers={"X-Session-Token": "maria-u"},
        json={"db_type": "mariadb", "host": "localhost", "port": 3306, "username": "u", "password": "p"},
    )
    assert c.status_code == 200
    cid = c.json()["connection_id"]
    imp = client.post(f"/api/connectors/{cid}/import", headers={"X-Session-Token": "maria-u"}, json={"database": "app_db", "table": "items"})
    assert imp.status_code == 200
    assert imp.json()["rows_imported"] == 1


@patch("psycopg2.connect")
def test_supabase_and_neon_cloud_postgres_connectors(mock_pg):
    conn = MagicMock()
    conn.closed = False
    cur = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    state = {"sql": ""}
    cur.execute.side_effect = lambda s, p=None: state.__setitem__("sql", s)
    cur.fetchone.side_effect = lambda: ("PostgreSQL 15.6",) if "version()" in state["sql"] else {"cnt": 1}
    cur.fetchall.side_effect = lambda: (
        [("postgres",)] if "pg_database" in state["sql"]
        else [("public",)] if "schemata" in state["sql"]
        else [("public", "users")] if "tables" in state["sql"]
        else [{"column_name": "id", "data_type": "uuid", "is_nullable": "NO"}] if "columns" in state["sql"]
        else [{"id": "u1"}]
    )
    mock_pg.return_value = conn

    for db_type, payload in [
        ("supabase", {"db_type": "supabase", "host": "db.project.supabase.co", "port": 5432, "username": "postgres", "password": "pw", "database": "postgres"}),
        ("neon", {"db_type": "neon", "uri": "postgresql://user:pw@ep-cool.us-east-2.aws.neon.tech/neondb?sslmode=require"}),
    ]:
        c = client.post("/api/connectors/connect", headers={"X-Session-Token": f"{db_type}-u"}, json=payload)
        assert c.status_code == 200
        # Verify SSL require was enforced
        assert mock_pg.call_args.kwargs.get("sslmode") == "require"
        cid = c.json()["connection_id"]
        imp = client.post(f"/api/connectors/{cid}/import", headers={"X-Session-Token": f"{db_type}-u"}, json={"database": "postgres", "table": "users"})
        assert imp.status_code == 200
        assert imp.json()["rows_imported"] == 1


@patch("pyodbc.drivers", return_value=["ODBC Driver 18 for SQL Server"])
@patch("pyodbc.connect")
def test_mssql_connector(mock_odbc_conn, _mock_drivers):
    conn = MagicMock()
    cur = MagicMock()
    conn.cursor.return_value = cur

    def exec_fn(sql, params=None):
        res = MagicMock()
        if "@@VERSION" in sql:
            res.fetchone.return_value = ("Microsoft SQL Server 2022",)
        elif "sys.databases" in sql:
            res.fetchall.return_value = [("SalesDW",)]
        elif "SCHEMATA" in sql:
            res.fetchall.return_value = [("dbo",)]
        elif "INFORMATION_SCHEMA.TABLES" in sql:
            res.fetchall.return_value = [("dbo", "Invoices")]
        elif "INFORMATION_SCHEMA.COLUMNS" in sql:
            res.fetchall.return_value = [("inv_id", "int", "NO"), ("total", "float", "YES")]
        elif "COUNT(*)" in sql:
            res.fetchone.return_value = (1,)
        else:
            res.description = [("inv_id",), ("total",)]
            res.fetchall.return_value = [(10, 199.95)]
        return res

    cur.execute.side_effect = exec_fn
    mock_odbc_conn.return_value = conn

    c = client.post(
        "/api/connectors/connect",
        headers={"X-Session-Token": "mssql-u"},
        json={"db_type": "mssql", "host": "localhost", "port": 1433, "username": "sa", "password": "pw", "auth_mode": "sql"},
    )
    assert c.status_code == 200
    cid = c.json()["connection_id"]
    imp = client.post(f"/api/connectors/{cid}/import", headers={"X-Session-Token": "mssql-u"}, json={"database": "SalesDW", "table": "Invoices"})
    assert imp.status_code == 200
    assert imp.json()["rows_imported"] == 1


@patch("redis.Redis")
def test_redis_connector(mock_redis_cls):
    r = MagicMock()
    r.info.side_effect = lambda section=None: {"redis_version": "7.2.4"} if section == "server" else {"db0": {"keys": 2}}
    r.scan.return_value = (0, ["user:1", "user:2"])
    r.type.side_effect = lambda k: "hash" if k == "user:1" else "string"
    r.ttl.return_value = -1
    r.dbsize.return_value = 2
    r.hgetall.return_value = {"name": "Alice", "plan": "pro"}
    r.get.return_value = "active"
    mock_redis_cls.return_value = r

    c = client.post(
        "/api/connectors/connect",
        headers={"X-Session-Token": "redis-u"},
        json={"db_type": "redis", "host": "localhost", "port": 6379, "db": 0},
    )
    assert c.status_code == 200
    cid = c.json()["connection_id"]
    tbls = client.get(f"/api/connectors/{cid}/tables?database=0", headers={"X-Session-Token": "redis-u"}).json()["tables"]
    assert "*" in tbls and "user:1" in tbls

    # Blocked write command
    bad = client.post(f"/api/connectors/{cid}/query", headers={"X-Session-Token": "redis-u"}, json={"query": "FLUSHALL"})
    assert bad.status_code == 400

    # Import hash key
    imp = client.post(f"/api/connectors/{cid}/import", headers={"X-Session-Token": "redis-u"}, json={"database": "0", "table": "user:1"})
    assert imp.status_code == 200
    assert imp.json()["rows_imported"] == 2


@patch("clickhouse_connect.get_client")
def test_clickhouse_connector(mock_ch_get):
    ch = MagicMock()
    ch.command.side_effect = lambda q: "24.3.1" if "version()" in q else 2

    def query_fn(q, settings=None):
        res = MagicMock()
        if "SHOW DATABASES" in q:
            res.result_rows = [("default",), ("telemetry",)]
        elif "SHOW TABLES" in q:
            res.result_rows = [("clicks",)]
        elif "DESCRIBE TABLE" in q:
            res.result_rows = [("ts", "DateTime"), ("clicks", "UInt64")]
        else:
            res.column_names = ["ts", "clicks"]
            res.result_rows = [("2026-01-01T00:00:00", 42), ("2026-01-02T00:00:00", 88)]
        return res

    ch.query.side_effect = query_fn
    mock_ch_get.return_value = ch

    c = client.post(
        "/api/connectors/connect",
        headers={"X-Session-Token": "ch-u"},
        json={"db_type": "clickhouse", "host": "localhost", "port": 8123, "username": "default", "password": ""},
    )
    assert c.status_code == 200
    cid = c.json()["connection_id"]
    imp = client.post(f"/api/connectors/{cid}/import", headers={"X-Session-Token": "ch-u"}, json={"database": "telemetry", "table": "clicks"})
    assert imp.status_code == 200
    assert imp.json()["rows_imported"] == 2
