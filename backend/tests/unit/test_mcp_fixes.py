import sqlite3
import ssl
from unittest.mock import MagicMock, patch

import pytest

from app.mcp.adapters.sql_adapters import MSSQLAdapter, MySQLAdapter, PostgresAdapter, SQLiteAdapter


def test_mysql_ssl_uses_real_ssl_context():
    adapter = MySQLAdapter()
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    with patch("pymysql.connect", return_value=mock_conn) as mock_connect:
        adapter._open({"host": "localhost", "port": 3306, "username": "u", "password": "p", "use_ssl": True})
        ssl_arg = mock_connect.call_args.kwargs.get("ssl")
        assert isinstance(ssl_arg, ssl.SSLContext)


def test_postgres_uri_preserves_all_sslmodes():
    adapter = PostgresAdapter()
    for mode in ("disable", "allow", "prefer", "require", "verify-ca", "verify-full"):
        cfg = adapter._normalize_cfg({"uri": f"postgresql://user:pw@db.example.com:5432/mydb?sslmode={mode}"})
        assert cfg["sslmode"] == mode
        assert cfg["database"] == "mydb"


def test_sqlite_connects_path_with_spaces(tmp_path):
    spaced_dir = tmp_path / "my test folder"
    spaced_dir.mkdir()
    db_path = spaced_dir / "shop data.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO items VALUES (1, 'Widget')")
    conn.commit()
    conn.close()

    adapter = SQLiteAdapter()
    res = adapter.connect({"file_path": str(db_path)})
    assert res["connected"] is True
    assert adapter.list_tables() == ["items"]
    prev = adapter.preview_table_data("items")
    assert prev["total_rows"] == 1
    adapter.close()


def test_mssql_driver_selection_and_legacy_safety():
    adapter = MSSQLAdapter()
    # 1. Prefers ODBC Driver 18 over legacy SQL Server
    with patch("pyodbc.drivers", return_value=["SQL Server", "ODBC Driver 18 for SQL Server"]), patch(
        "pyodbc.connect"
    ) as mock_conn:
        adapter._open({"host": "localhost", "port": 1433, "username": "sa", "password": "pw", "use_ssl": True})
        conn_str = mock_conn.call_args.args[0]
        assert "DRIVER={ODBC Driver 18 for SQL Server}" in conn_str
        assert "TrustServerCertificate=yes" in conn_str
        assert "Encrypt=yes" in conn_str

    # 2. Legacy driver omits TrustServerCertificate=yes when TLS off
    with patch("pyodbc.drivers", return_value=["SQL Server"]), patch("pyodbc.connect") as mock_conn:
        adapter._open({"host": "localhost", "port": 1433, "username": "sa", "password": "pw", "use_ssl": False})
        conn_str = mock_conn.call_args.args[0]
        assert "DRIVER={SQL Server}" in conn_str
        assert "TrustServerCertificate" not in conn_str

    # 3. Legacy driver with TLS on gives actionable error
    with patch("pyodbc.drivers", return_value=["SQL Server"]):
        with pytest.raises(RuntimeError, match="ODBC Driver 18"):
            adapter._open({"host": "localhost", "port": 1433, "username": "sa", "password": "pw", "use_ssl": True})

    # 4. Missing driver gives actionable error
    with patch("pyodbc.drivers", return_value=[]):
        with pytest.raises(RuntimeError, match="No SQL Server ODBC driver"):
            adapter._open({"host": "localhost", "port": 1433, "username": "sa", "password": "pw"})
