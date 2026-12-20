from typing import Any, Dict, List, Optional
import os
import ssl
from pathlib import Path
from urllib.parse import parse_qs, urlparse, unquote

from app.config.config import settings
from app.mcp.adapters.base import BaseDatabaseAdapter, serialize_scalar, write_rows_via_polars
from app.mcp.security import (
    redact_secrets,
    validate_identifier,
    validate_local_db_path,
    validate_postgres_uri,
    validate_readonly_sql,
    validate_safe_host,
)


class MySQLAdapter(BaseDatabaseAdapter):
    db_type = "mysql"

    def __init__(self):
        self.conn = None
        self.config: Dict[str, Any] = {}

    @staticmethod
    def _quote(name: str) -> str:
        clean = validate_identifier(name, "MySQL identifier")
        return "`" + clean.replace("`", "``") + "`"

    def _open(self, cfg: Dict[str, Any]):
        import pymysql
        import pymysql.cursors

        host = validate_safe_host(cfg["host"])
        port = int(cfg.get("port") or 3306)
        ssl_cfg = ssl.create_default_context() if cfg.get("use_ssl") else None
        conn = pymysql.connect(
            host=host,
            port=port,
            user=cfg["username"],
            password=cfg.get("password") or "",
            database=cfg.get("database") or None,
            connect_timeout=5,
            read_timeout=15,
            write_timeout=15,
            cursorclass=pymysql.cursors.DictCursor,
            charset="utf8mb4",
            ssl=ssl_cfg,
            local_infile=False,
        )
        with conn.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
        return conn

    def _ensure_conn(self, database: Optional[str] = None):
        if self.conn is None:
            raise ValueError("Connection is not active.")
        try:
            self.conn.ping(reconnect=True)
        except Exception:
            self.conn = self._open(self.config)
        if database:
            self.conn.select_db(validate_identifier(database, "database"))
        return self.conn

    def connect(self, config: Dict[str, Any]) -> Dict[str, Any]:
        self.config = dict(config)
        try:
            self.conn = self._open(self.config)
            with self.conn.cursor() as cur:
                cur.execute("SELECT VERSION() AS version")
                ver = (cur.fetchone() or {}).get("version")
            return {
                "connected": True,
                "db_type": self.db_type,
                "server_version": ver,
                "default_database": self.config.get("database") or None,
            }
        except Exception as exc:
            raise RuntimeError(
                f"{self.db_type.upper()} connection failed: {redact_secrets(str(exc), config.get('password'))}"
            ) from exc

    def list_databases(self) -> List[str]:
        conn = self._ensure_conn()
        sys_dbs = {"information_schema", "performance_schema", "mysql", "sys"}
        with conn.cursor() as cur:
            cur.execute("SHOW DATABASES")
            rows = cur.fetchall()
        return [list(r.values())[0] for r in rows if list(r.values())[0] not in sys_dbs]

    def list_schemas(self, database: Optional[str] = None) -> List[str]:
        return [database] if database else self.list_databases()[:1] or ["default"]

    def list_tables(self, database: Optional[str] = None, schema: Optional[str] = None) -> List[str]:
        target_db = database or schema or self.config.get("database")
        if not target_db:
            raise ValueError("Database name is required to list tables.")
        conn = self._ensure_conn(database=target_db)
        with conn.cursor() as cur:
            cur.execute("SHOW FULL TABLES WHERE Table_type IN ('BASE TABLE', 'VIEW')")
            rows = cur.fetchall()
        return [list(r.values())[0] for r in rows]

    def get_table_schema(
        self, table: str, database: Optional[str] = None, schema: Optional[str] = None
    ) -> Dict[str, Any]:
        target_db = database or schema or self.config.get("database")
        if not target_db:
            raise ValueError("Database name is required.")
        conn = self._ensure_conn(database=target_db)
        clean_db = validate_identifier(target_db, "database")
        clean_tbl = validate_identifier(table, "table")
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COLUMN_NAME, DATA_TYPE, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
                ORDER BY ORDINAL_POSITION
                """,
                (clean_db, clean_tbl),
            )
            cols = cur.fetchall()
            cur.execute(
                "SELECT TABLE_ROWS FROM information_schema.TABLES WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
                (clean_db, clean_tbl),
            )
            tinfo = cur.fetchone() or {}
        return {
            "database": clean_db,
            "schema": clean_db,
            "table": clean_tbl,
            "estimated_rows": tinfo.get("TABLE_ROWS"),
            "columns": [
                {
                    "name": c["COLUMN_NAME"],
                    "type": c["DATA_TYPE"],
                    "full_type": c["COLUMN_TYPE"],
                    "nullable": c["IS_NULLABLE"] == "YES",
                    "key": c["COLUMN_KEY"] or None,
                }
                for c in cols
            ],
        }

    def preview_table_data(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        target_db = database or schema or self.config.get("database")
        safe_limit = max(1, min(int(limit or 25), 100))
        safe_offset = max(0, int(offset or 0))
        conn = self._ensure_conn(database=target_db)
        q_ref = f"{self._quote(target_db)}.{self._quote(table)}"
        clean_db = validate_identifier(target_db, "database")
        clean_tbl = validate_identifier(table, "table")
        with conn.cursor() as cur:
            cur.execute(
                "SELECT TABLE_ROWS FROM information_schema.TABLES WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
                (clean_db, clean_tbl),
            )
            tinfo = cur.fetchone() or {}
            est_rows = tinfo.get("TABLE_ROWS")
            if isinstance(est_rows, (int, float)) and est_rows >= 50000:
                total = int(est_rows)
            else:
                cur.execute(f"SELECT COUNT(*) AS cnt FROM {q_ref}")
                total = int((cur.fetchone() or {}).get("cnt", 0))
            cur.execute(f"SELECT * FROM {q_ref} LIMIT %s OFFSET %s", (safe_limit, safe_offset))
            rows = cur.fetchall()
        cols = list(rows[0].keys()) if rows else [
            c["name"] for c in self.get_table_schema(table, database=target_db)["columns"]
        ]
        serialized = [{k: serialize_scalar(v) for k, v in r.items()} for r in rows]
        return {
            "database": target_db,
            "schema": target_db,
            "table": table,
            "columns": cols,
            "rows": serialized,
            "returned_rows": len(serialized),
            "total_rows": total,
            "limit": safe_limit,
            "offset": safe_offset,
        }

    def execute_readonly_query(
        self, query: str, database: Optional[str] = None, limit: int = 100
    ) -> Dict[str, Any]:
        safe_sql = validate_readonly_sql(query)
        safe_limit = max(1, min(int(limit or 100), 500))
        target_db = database or self.config.get("database")
        conn = self._ensure_conn(database=target_db)
        with conn.cursor() as cur:
            cur.execute(safe_sql)
            rows = cur.fetchmany(safe_limit)
        cols = list(rows[0].keys()) if rows else []
        serialized = [{k: serialize_scalar(v) for k, v in r.items()} for r in rows]
        return {"columns": cols, "rows": serialized, "returned_rows": len(serialized)}

    def import_table(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        output_dir: Optional[str] = None,
        max_rows: Optional[int] = None,
    ) -> Dict[str, Any]:
        target_db = database or schema or self.config.get("database")
        cap = min(int(max_rows or settings.MCP_MAX_IMPORT_ROWS), settings.MCP_MAX_IMPORT_ROWS)
        conn = self._ensure_conn(database=target_db)
        q_ref = f"{self._quote(target_db)}.{self._quote(table)}"
        with conn.cursor() as cur:
            cur.execute(f"SELECT * FROM {q_ref} LIMIT %s", (cap,))
            rows = cur.fetchall()
        cols = list(rows[0].keys()) if rows else [
            c["name"] for c in self.get_table_schema(table, database=target_db)["columns"]
        ]
        return write_rows_via_polars(rows, cols, f"{target_db}_{table}.csv", output_dir=output_dir)

    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None


class MariaDBAdapter(MySQLAdapter):
    db_type = "mariadb"


class PostgresAdapter(BaseDatabaseAdapter):
    db_type = "postgresql"
    default_sslmode = "prefer"

    def __init__(self):
        self.conn = None
        self.config: Dict[str, Any] = {}
        self.active_db: Optional[str] = None

    @staticmethod
    def _quote(name: str) -> str:
        clean = validate_identifier(name, "PostgreSQL identifier")
        return '"' + clean.replace('"', '""') + '"'

    @staticmethod
    def _split_table(table: str, schema: Optional[str] = None):
        if "." in table:
            sch, tbl = table.split(".", 1)
            return validate_identifier(sch, "schema"), validate_identifier(tbl, "table")
        return validate_identifier(schema or "public", "schema"), validate_identifier(table, "table")

    def _normalize_cfg(self, cfg: Dict[str, Any]) -> Dict[str, Any]:
        norm = dict(cfg)
        if norm.get("uri"):
            uri = validate_postgres_uri(norm["uri"])
            parsed = urlparse(uri)
            norm["host"] = parsed.hostname
            norm["port"] = parsed.port or 5432
            norm["username"] = unquote(parsed.username or "")
            norm["password"] = unquote(parsed.password or "")
            db_from_uri = parsed.path.lstrip("/")
            if db_from_uri and not norm.get("database"):
                norm["database"] = db_from_uri
            query_params = {k.lower(): v for k, v in parse_qs(parsed.query).items()}
            if "sslmode" in query_params and query_params["sslmode"]:
                mode_val = query_params["sslmode"][0].strip().lower()
                if mode_val in {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}:
                    norm["sslmode"] = mode_val
        return norm

    def _open(self, cfg: Dict[str, Any], database_override: Optional[str] = None):
        import psycopg2

        norm = self._normalize_cfg(cfg)
        host = validate_safe_host(norm.get("host") or "")
        port = int(norm.get("port") or 5432)
        dbname = database_override or norm.get("database") or "postgres"
        sslmode = norm.get("sslmode") or ("require" if norm.get("use_ssl") else self.default_sslmode)
        conn = psycopg2.connect(
            host=host,
            port=port,
            user=norm.get("username"),
            password=norm.get("password") or "",
            dbname=dbname,
            connect_timeout=5,
            sslmode=sslmode,
            options="-c statement_timeout=15000",
        )
        conn.set_session(readonly=True, autocommit=True)
        return conn, dbname

    def _ensure_conn(self, database: Optional[str] = None):
        if self.conn is None:
            raise ValueError("Connection is not active.")
        target_db = database or self.active_db or self.config.get("database") or "postgres"
        if database and self.active_db != target_db:
            self.close()
            self.conn, self.active_db = self._open(self.config, database_override=target_db)
        elif getattr(self.conn, "closed", 0):
            self.conn, self.active_db = self._open(self.config, database_override=target_db)
        return self.conn

    def connect(self, config: Dict[str, Any]) -> Dict[str, Any]:
        self.config = dict(config)
        try:
            self.conn, self.active_db = self._open(self.config)
            with self.conn.cursor() as cur:
                cur.execute("SELECT version()")
                ver = cur.fetchone()[0]
            return {
                "connected": True,
                "db_type": self.db_type,
                "server_version": ver,
                "default_database": self.active_db,
            }
        except Exception as exc:
            raise RuntimeError(
                f"{self.db_type.upper()} connection failed: {redact_secrets(str(exc), config.get('password'))}"
            ) from exc

    def list_databases(self) -> List[str]:
        conn = self._ensure_conn()
        with conn.cursor() as cur:
            cur.execute("SELECT datname FROM pg_database WHERE datistemplate = false ORDER BY datname")
            return [r[0] for r in cur.fetchall()]

    def list_schemas(self, database: Optional[str] = None) -> List[str]:
        conn = self._ensure_conn(database=database)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT schema_name FROM information_schema.schemata
                WHERE schema_name NOT IN ('pg_catalog', 'information_schema')
                  AND schema_name NOT LIKE 'pg_toast%'
                ORDER BY schema_name
                """
            )
            return [r[0] for r in cur.fetchall()]

    def list_tables(self, database: Optional[str] = None, schema: Optional[str] = None) -> List[str]:
        conn = self._ensure_conn(database=database)
        with conn.cursor() as cur:
            if schema:
                clean_sch = validate_identifier(schema, "schema")
                cur.execute(
                    """
                    SELECT table_name FROM information_schema.tables
                    WHERE table_schema = %s AND table_type IN ('BASE TABLE', 'VIEW')
                    ORDER BY table_name
                    """,
                    (clean_sch,),
                )
                return [r[0] for r in cur.fetchall()]
            cur.execute(
                """
                SELECT table_schema, table_name FROM information_schema.tables
                WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
                  AND table_type IN ('BASE TABLE', 'VIEW')
                ORDER BY table_schema, table_name
                """
            )
            return [f"{r[0]}.{r[1]}" if r[0] != "public" else r[1] for r in cur.fetchall()]

    def get_table_schema(
        self, table: str, database: Optional[str] = None, schema: Optional[str] = None
    ) -> Dict[str, Any]:
        import psycopg2.extras

        conn = self._ensure_conn(database=database)
        sch_name, tbl_name = self._split_table(table, schema)
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                """
                SELECT column_name, data_type, is_nullable
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s
                ORDER BY ordinal_position
                """,
                (sch_name, tbl_name),
            )
            cols = cur.fetchall()
        return {
            "database": database or self.active_db,
            "schema": sch_name,
            "table": tbl_name,
            "columns": [
                {"name": c["column_name"], "type": c["data_type"], "nullable": c["is_nullable"] == "YES"}
                for c in cols
            ],
        }

    def preview_table_data(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        import psycopg2.extras

        safe_limit = max(1, min(int(limit or 25), 100))
        safe_offset = max(0, int(offset or 0))
        conn = self._ensure_conn(database=database)
        sch_name, tbl_name = self._split_table(table, schema)
        q_ref = f"{self._quote(sch_name)}.{self._quote(tbl_name)}"
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(f"SELECT COUNT(*) AS cnt FROM {q_ref}")
            total = int(cur.fetchone()["cnt"])
            cur.execute(f"SELECT * FROM {q_ref} LIMIT %s OFFSET %s", (safe_limit, safe_offset))
            rows = [dict(r) for r in cur.fetchall()]
        cols = list(rows[0].keys()) if rows else [
            c["name"] for c in self.get_table_schema(table, database=database, schema=sch_name)["columns"]
        ]
        serialized = [{k: serialize_scalar(v) for k, v in r.items()} for r in rows]
        return {
            "database": database or self.active_db,
            "schema": sch_name,
            "table": table,
            "columns": cols,
            "rows": serialized,
            "returned_rows": len(serialized),
            "total_rows": total,
            "limit": safe_limit,
            "offset": safe_offset,
        }

    def execute_readonly_query(
        self, query: str, database: Optional[str] = None, limit: int = 100
    ) -> Dict[str, Any]:
        import psycopg2.extras

        safe_sql = validate_readonly_sql(query)
        safe_limit = max(1, min(int(limit or 100), 500))
        conn = self._ensure_conn(database=database)
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(safe_sql)
            rows = [dict(r) for r in cur.fetchmany(safe_limit)]
        cols = list(rows[0].keys()) if rows else []
        serialized = [{k: serialize_scalar(v) for k, v in r.items()} for r in rows]
        return {"columns": cols, "rows": serialized, "returned_rows": len(serialized)}

    def import_table(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        output_dir: Optional[str] = None,
        max_rows: Optional[int] = None,
    ) -> Dict[str, Any]:
        import psycopg2.extras

        cap = min(int(max_rows or settings.MCP_MAX_IMPORT_ROWS), settings.MCP_MAX_IMPORT_ROWS)
        conn = self._ensure_conn(database=database)
        sch_name, tbl_name = self._split_table(table, schema)
        q_ref = f"{self._quote(sch_name)}.{self._quote(tbl_name)}"
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(f"SELECT * FROM {q_ref} LIMIT %s", (cap,))
            rows = [dict(r) for r in cur.fetchall()]
        cols = list(rows[0].keys()) if rows else [
            c["name"] for c in self.get_table_schema(table, database=database, schema=sch_name)["columns"]
        ]
        db_label = (database or self.active_db or "postgres").replace(".", "_")
        return write_rows_via_polars(rows, cols, f"{db_label}_{tbl_name}.csv", output_dir=output_dir)

    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None


class SupabaseAdapter(PostgresAdapter):
    db_type = "supabase"
    default_sslmode = "require"


class NeonAdapter(PostgresAdapter):
    db_type = "neon"
    default_sslmode = "require"


class SQLiteAdapter(BaseDatabaseAdapter):
    db_type = "sqlite"

    def __init__(self):
        self.conn = None
        self.file_path: str = ""

    @staticmethod
    def _quote(name: str) -> str:
        clean = validate_identifier(name, "SQLite identifier")
        return '"' + clean.replace('"', '""') + '"'

    def connect(self, config: Dict[str, Any]) -> Dict[str, Any]:
        import sqlite3

        raw_path = config.get("file_path") or config.get("database") or ""
        try:
            self.file_path = validate_local_db_path(raw_path, allow_memory=False)
            if "?" in self.file_path or "#" in self.file_path:
                raise ValueError("Invalid characters in SQLite file path.")
            uri_path = f"{Path(self.file_path).as_uri()}?mode=ro"
            self.conn = sqlite3.connect(uri_path, uri=True, timeout=5.0, check_same_thread=False)
            _allowed_actions = {
                sqlite3.SQLITE_SELECT,
                sqlite3.SQLITE_READ,
                sqlite3.SQLITE_FUNCTION,
                sqlite3.SQLITE_PRAGMA,
            }
            self.conn.set_authorizer(
                lambda action, *_args: sqlite3.SQLITE_OK if action in _allowed_actions else sqlite3.SQLITE_DENY
            )
            self.conn.row_factory = sqlite3.Row
            ver = self.conn.execute("SELECT sqlite_version()").fetchone()[0]
            return {
                "connected": True,
                "db_type": self.db_type,
                "server_version": ver,
                "default_database": os.path.basename(self.file_path),
            }
        except Exception as exc:
            raise RuntimeError(f"SQLite connection failed: {exc}") from exc

    def list_databases(self) -> List[str]:
        return [os.path.basename(self.file_path) or "main"]

    def list_schemas(self, database: Optional[str] = None) -> List[str]:
        return ["main"]

    def list_tables(self, database: Optional[str] = None, schema: Optional[str] = None) -> List[str]:
        if not self.conn:
            raise ValueError("SQLite connection is not active.")
        cur = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        return [r[0] for r in cur.fetchall()]

    def get_table_schema(
        self, table: str, database: Optional[str] = None, schema: Optional[str] = None
    ) -> Dict[str, Any]:
        if not self.conn:
            raise ValueError("SQLite connection is not active.")
        q_tbl = self._quote(table)
        rows = self.conn.execute(f"PRAGMA table_info({q_tbl})").fetchall()
        return {
            "database": os.path.basename(self.file_path),
            "schema": "main",
            "table": table,
            "columns": [
                {
                    "name": r["name"],
                    "type": r["type"] or "TEXT",
                    "nullable": r["notnull"] == 0,
                    "key": "PRI" if r["pk"] else None,
                }
                for r in rows
            ],
        }

    def preview_table_data(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        if not self.conn:
            raise ValueError("SQLite connection is not active.")
        safe_limit = max(1, min(int(limit or 25), 100))
        safe_offset = max(0, int(offset or 0))
        q_tbl = self._quote(table)
        total = int(self.conn.execute(f"SELECT COUNT(*) FROM {q_tbl}").fetchone()[0])
        rows = [dict(r) for r in self.conn.execute(f"SELECT * FROM {q_tbl} LIMIT ? OFFSET ?", (safe_limit, safe_offset)).fetchall()]
        cols = list(rows[0].keys()) if rows else [c["name"] for c in self.get_table_schema(table)["columns"]]
        serialized = [{k: serialize_scalar(v) for k, v in r.items()} for r in rows]
        return {
            "database": os.path.basename(self.file_path),
            "schema": "main",
            "table": table,
            "columns": cols,
            "rows": serialized,
            "returned_rows": len(serialized),
            "total_rows": total,
            "limit": safe_limit,
            "offset": safe_offset,
        }

    def execute_readonly_query(
        self, query: str, database: Optional[str] = None, limit: int = 100
    ) -> Dict[str, Any]:
        if not self.conn:
            raise ValueError("SQLite connection is not active.")
        safe_sql = validate_readonly_sql(query)
        safe_limit = max(1, min(int(limit or 100), 500))
        cur = self.conn.execute(safe_sql)
        rows = [dict(r) for r in cur.fetchmany(safe_limit)]
        cols = list(rows[0].keys()) if rows else ([d[0] for d in (cur.description or [])])
        serialized = [{k: serialize_scalar(v) for k, v in r.items()} for r in rows]
        return {"columns": cols, "rows": serialized, "returned_rows": len(serialized)}

    def import_table(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        output_dir: Optional[str] = None,
        max_rows: Optional[int] = None,
    ) -> Dict[str, Any]:
        if not self.conn:
            raise ValueError("SQLite connection is not active.")
        cap = min(int(max_rows or settings.MCP_MAX_IMPORT_ROWS), settings.MCP_MAX_IMPORT_ROWS)
        q_tbl = self._quote(table)
        rows = [dict(r) for r in self.conn.execute(f"SELECT * FROM {q_tbl} LIMIT ?", (cap,)).fetchall()]
        cols = list(rows[0].keys()) if rows else [c["name"] for c in self.get_table_schema(table)["columns"]]
        return write_rows_via_polars(rows, cols, f"sqlite_{table}.csv", output_dir=output_dir)

    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None


class DuckDBAdapter(BaseDatabaseAdapter):
    db_type = "duckdb"

    def __init__(self):
        self.conn = None
        self.file_path: str = ":memory:"

    @staticmethod
    def _quote(name: str) -> str:
        clean = validate_identifier(name, "DuckDB identifier")
        return '"' + clean.replace('"', '""') + '"'

    def connect(self, config: Dict[str, Any]) -> Dict[str, Any]:
        import duckdb

        raw_path = (config.get("file_path") or config.get("database") or ":memory:").strip()
        try:
            self.file_path = validate_local_db_path(raw_path, allow_memory=True)
            is_mem = self.file_path == ":memory:"
            self.conn = duckdb.connect(
                database=self.file_path,
                read_only=not is_mem,
                config={"enable_external_access": False, "allow_unsigned_extensions": False},
            )
            ver = self.conn.execute("SELECT version()").fetchone()[0]
            return {
                "connected": True,
                "db_type": self.db_type,
                "server_version": ver,
                "default_database": "memory" if is_mem else os.path.basename(self.file_path),
            }
        except Exception as exc:
            raise RuntimeError(f"DuckDB connection failed: {exc}") from exc

    def list_databases(self) -> List[str]:
        if not self.conn:
            raise ValueError("DuckDB connection is not active.")
        rows = self.conn.execute("SELECT database_name FROM duckdb_databases() WHERE internal = false").fetchall()
        return [r[0] for r in rows] or ["memory"]

    def list_schemas(self, database: Optional[str] = None) -> List[str]:
        if not self.conn:
            raise ValueError("DuckDB connection is not active.")
        rows = self.conn.execute(
            "SELECT DISTINCT schema_name FROM information_schema.schemata WHERE schema_name NOT IN ('pg_catalog', 'information_schema') ORDER BY schema_name"
        ).fetchall()
        return [r[0] for r in rows] or ["main"]

    def list_tables(self, database: Optional[str] = None, schema: Optional[str] = None) -> List[str]:
        if not self.conn:
            raise ValueError("DuckDB connection is not active.")
        if schema:
            clean_sch = validate_identifier(schema, "schema")
            rows = self.conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = ? ORDER BY table_name",
                [clean_sch],
            ).fetchall()
            return [r[0] for r in rows]
        rows = self.conn.execute(
            "SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema NOT IN ('pg_catalog', 'information_schema') ORDER BY table_schema, table_name"
        ).fetchall()
        return [f"{r[0]}.{r[1]}" if r[0] != "main" else r[1] for r in rows]

    def get_table_schema(
        self, table: str, database: Optional[str] = None, schema: Optional[str] = None
    ) -> Dict[str, Any]:
        if not self.conn:
            raise ValueError("DuckDB connection is not active.")
        sch = validate_identifier(schema or "main", "schema")
        tbl = validate_identifier(table.split(".")[-1], "table")
        rows = self.conn.execute(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns WHERE table_schema = ? AND table_name = ? ORDER BY ordinal_position",
            [sch, tbl],
        ).fetchall()
        return {
            "database": database or "memory",
            "schema": sch,
            "table": tbl,
            "columns": [
                {"name": r[0], "type": r[1], "nullable": r[2] == "YES"} for r in rows
            ],
        }

    def preview_table_data(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        if not self.conn:
            raise ValueError("DuckDB connection is not active.")
        safe_limit = max(1, min(int(limit or 25), 100))
        safe_offset = max(0, int(offset or 0))
        sch = schema or (table.split(".", 1)[0] if "." in table else "main")
        tbl = table.split(".", 1)[1] if "." in table else table
        q_ref = f"{self._quote(sch)}.{self._quote(tbl)}"
        total = int(self.conn.execute(f"SELECT COUNT(*) FROM {q_ref}").fetchone()[0])
        rel = self.conn.execute(f"SELECT * FROM {q_ref} LIMIT ? OFFSET ?", [safe_limit, safe_offset])
        cols = [d[0] for d in rel.description]
        rows = [{cols[i]: serialize_scalar(row[i]) for i in range(len(cols))} for row in rel.fetchall()]
        return {
            "database": database or "memory",
            "schema": sch,
            "table": table,
            "columns": cols,
            "rows": rows,
            "returned_rows": len(rows),
            "total_rows": total,
            "limit": safe_limit,
            "offset": safe_offset,
        }

    def execute_readonly_query(
        self, query: str, database: Optional[str] = None, limit: int = 100
    ) -> Dict[str, Any]:
        if not self.conn:
            raise ValueError("DuckDB connection is not active.")
        safe_sql = validate_readonly_sql(query)
        safe_limit = max(1, min(int(limit or 100), 500))
        rel = self.conn.execute(safe_sql)
        cols = [d[0] for d in (rel.description or [])]
        rows = [{cols[i]: serialize_scalar(row[i]) for i in range(len(cols))} for row in rel.fetchmany(safe_limit)]
        return {"columns": cols, "rows": rows, "returned_rows": len(rows)}

    def import_table(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        output_dir: Optional[str] = None,
        max_rows: Optional[int] = None,
    ) -> Dict[str, Any]:
        if not self.conn:
            raise ValueError("DuckDB connection is not active.")
        cap = min(int(max_rows or settings.MCP_MAX_IMPORT_ROWS), settings.MCP_MAX_IMPORT_ROWS)
        sch = schema or (table.split(".", 1)[0] if "." in table else "main")
        tbl = table.split(".", 1)[1] if "." in table else table
        q_ref = f"{self._quote(sch)}.{self._quote(tbl)}"
        rel = self.conn.execute(f"SELECT * FROM {q_ref} LIMIT ?", [cap])
        cols = [d[0] for d in (rel.description or [])]
        rows = [{cols[i]: row[i] for i in range(len(cols))} for row in rel.fetchall()]
        return write_rows_via_polars(rows, cols, f"duckdb_{tbl}.csv", output_dir=output_dir)

    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None


class MSSQLAdapter(BaseDatabaseAdapter):
    db_type = "mssql"

    def __init__(self):
        self.conn = None
        self.config: Dict[str, Any] = {}

    @staticmethod
    def _quote(name: str) -> str:
        clean = validate_identifier(name, "SQL Server identifier")
        return "[" + clean.replace("]", "]]") + "]"

    def _open(self, cfg: Dict[str, Any], database_override: Optional[str] = None):
        import pyodbc

        host = validate_safe_host(cfg.get("host") or "")
        port = int(cfg.get("port") or 1433)
        dbname = database_override or cfg.get("database") or "master"
        auth_mode = (cfg.get("auth_mode") or "sql").lower()
        sql_drivers = [d for d in pyodbc.drivers() if "SQL Server" in d]
        if not sql_drivers:
            raise RuntimeError(
                "No SQL Server ODBC driver is installed on this machine. Install 'ODBC Driver 18 for SQL Server' from Microsoft and retry."
            )
        sql_drivers.sort(
            key=lambda d: (
                0 if "ODBC Driver 18" in d else 1 if "ODBC Driver 17" in d else 2 if "ODBC Driver" in d else 3,
                d,
            )
        )
        driver = sql_drivers[0]
        is_modern_odbc = "ODBC Driver" in driver

        def _clean_odbc(val: str, field: str) -> str:
            if any(ch in val for ch in (";", "{", "}", "\r", "\n", "\x00")):
                raise ValueError(f"Invalid characters in SQL Server {field}.")
            return val

        safe_host = _clean_odbc(host, "host")
        safe_db = _clean_odbc(dbname, "database")
        parts = [
            f"DRIVER={{{driver}}}",
            f"SERVER={safe_host},{port}",
            f"DATABASE={safe_db}",
        ]
        if is_modern_odbc:
            parts.append("TrustServerCertificate=yes")
            if cfg.get("use_ssl"):
                parts.append("Encrypt=yes")
        elif cfg.get("use_ssl"):
            raise RuntimeError(
                f"Installed driver '{driver}' is legacy and does not support TLS Encrypt=yes. Install 'ODBC Driver 18 for SQL Server' for encrypted SQL Server connections."
            )
        if auth_mode == "windows":
            parts.append("Trusted_Connection=yes")
        else:
            safe_user = _clean_odbc(str(cfg.get("username") or ""), "username")
            safe_pwd = _clean_odbc(str(cfg.get("password") or ""), "password")
            parts.append(f"UID={safe_user}")
            parts.append(f"PWD={safe_pwd}")
        return pyodbc.connect(";".join(parts), timeout=5, readonly=True)

    def _ensure_conn(self, database: Optional[str] = None):
        if self.conn is None:
            raise ValueError("SQL Server connection is not active.")
        if database and database != self.config.get("database"):
            self.close()
            self.config["database"] = database
            self.conn = self._open(self.config, database_override=database)
        return self.conn

    def connect(self, config: Dict[str, Any]) -> Dict[str, Any]:
        self.config = dict(config)
        try:
            self.conn = self._open(self.config)
            cur = self.conn.cursor()
            ver = cur.execute("SELECT @@VERSION").fetchone()[0]
            return {
                "connected": True,
                "db_type": self.db_type,
                "server_version": str(ver).splitlines()[0],
                "default_database": self.config.get("database") or "master",
            }
        except Exception as exc:
            raise RuntimeError(
                f"SQL Server connection failed: {redact_secrets(str(exc), config.get('password'))}"
            ) from exc

    def list_databases(self) -> List[str]:
        conn = self._ensure_conn()
        sys_dbs = {"master", "tempdb", "model", "msdb"}
        rows = conn.cursor().execute("SELECT name FROM sys.databases ORDER BY name").fetchall()
        return [r[0] for r in rows if r[0] not in sys_dbs] or ["master"]

    def list_schemas(self, database: Optional[str] = None) -> List[str]:
        conn = self._ensure_conn(database=database)
        rows = conn.cursor().execute(
            "SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME NOT IN ('INFORMATION_SCHEMA', 'sys') ORDER BY SCHEMA_NAME"
        ).fetchall()
        return [r[0] for r in rows] or ["dbo"]

    def list_tables(self, database: Optional[str] = None, schema: Optional[str] = None) -> List[str]:
        conn = self._ensure_conn(database=database)
        if schema:
            clean_sch = validate_identifier(schema, "schema")
            rows = conn.cursor().execute(
                "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = ? AND TABLE_TYPE IN ('BASE TABLE', 'VIEW') ORDER BY TABLE_NAME",
                (clean_sch,),
            ).fetchall()
            return [r[0] for r in rows]
        rows = conn.cursor().execute(
            "SELECT TABLE_SCHEMA, TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE IN ('BASE TABLE', 'VIEW') ORDER BY TABLE_SCHEMA, TABLE_NAME"
        ).fetchall()
        return [f"{r[0]}.{r[1]}" if r[0] != "dbo" else r[1] for r in rows]

    def get_table_schema(
        self, table: str, database: Optional[str] = None, schema: Optional[str] = None
    ) -> Dict[str, Any]:
        conn = self._ensure_conn(database=database)
        sch = schema or (table.split(".", 1)[0] if "." in table else "dbo")
        tbl = table.split(".", 1)[1] if "." in table else table
        rows = conn.cursor().execute(
            "SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? ORDER BY ORDINAL_POSITION",
            (validate_identifier(sch, "schema"), validate_identifier(tbl, "table")),
        ).fetchall()
        return {
            "database": database or self.config.get("database") or "master",
            "schema": sch,
            "table": tbl,
            "columns": [{"name": r[0], "type": r[1], "nullable": r[2] == "YES"} for r in rows],
        }

    def preview_table_data(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        safe_limit = max(1, min(int(limit or 25), 100))
        safe_offset = max(0, int(offset or 0))
        conn = self._ensure_conn(database=database)
        sch = schema or (table.split(".", 1)[0] if "." in table else "dbo")
        tbl = table.split(".", 1)[1] if "." in table else table
        q_ref = f"{self._quote(sch)}.{self._quote(tbl)}"
        cur = conn.cursor()
        total = int(cur.execute(f"SELECT COUNT(*) FROM {q_ref}").fetchone()[0])
        res = cur.execute(
            f"SELECT * FROM {q_ref} ORDER BY (SELECT NULL) OFFSET ? ROWS FETCH NEXT ? ROWS ONLY",
            (safe_offset, safe_limit),
        )
        cols = [d[0] for d in res.description]
        rows = [{cols[i]: serialize_scalar(r[i]) for i in range(len(cols))} for r in res.fetchall()]
        return {
            "database": database or self.config.get("database"),
            "schema": sch,
            "table": table,
            "columns": cols,
            "rows": rows,
            "returned_rows": len(rows),
            "total_rows": total,
            "limit": safe_limit,
            "offset": safe_offset,
        }

    def execute_readonly_query(
        self, query: str, database: Optional[str] = None, limit: int = 100
    ) -> Dict[str, Any]:
        safe_sql = validate_readonly_sql(query)
        safe_limit = max(1, min(int(limit or 100), 500))
        conn = self._ensure_conn(database=database)
        res = conn.cursor().execute(safe_sql)
        cols = [d[0] for d in (res.description or [])]
        rows = [{cols[i]: serialize_scalar(r[i]) for i in range(len(cols))} for r in res.fetchmany(safe_limit)]
        return {"columns": cols, "rows": rows, "returned_rows": len(rows)}

    def import_table(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        output_dir: Optional[str] = None,
        max_rows: Optional[int] = None,
    ) -> Dict[str, Any]:
        cap = min(int(max_rows or settings.MCP_MAX_IMPORT_ROWS), settings.MCP_MAX_IMPORT_ROWS)
        conn = self._ensure_conn(database=database)
        sch = schema or (table.split(".", 1)[0] if "." in table else "dbo")
        tbl = table.split(".", 1)[1] if "." in table else table
        q_ref = f"{self._quote(sch)}.{self._quote(tbl)}"
        res = conn.cursor().execute(f"SELECT TOP {int(cap)} * FROM {q_ref}")
        cols = [d[0] for d in res.description]
        rows = [{cols[i]: r[i] for i in range(len(cols))} for r in res.fetchall()]
        return write_rows_via_polars(rows, cols, f"mssql_{tbl}.csv", output_dir=output_dir)

    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None


class ClickHouseAdapter(BaseDatabaseAdapter):
    db_type = "clickhouse"

    def __init__(self):
        self.client = None
        self.config: Dict[str, Any] = {}

    @staticmethod
    def _quote(name: str) -> str:
        clean = validate_identifier(name, "ClickHouse identifier")
        return "`" + clean.replace("`", "``") + "`"

    def connect(self, config: Dict[str, Any]) -> Dict[str, Any]:
        import clickhouse_connect

        self.config = dict(config)
        try:
            host = validate_safe_host(config.get("host") or "")
            port = int(config.get("port") or (8443 if config.get("use_ssl") else 8123))
            self.client = clickhouse_connect.get_client(
                host=host,
                port=port,
                username=config.get("username") or "default",
                password=config.get("password") or "",
                database=config.get("database") or "default",
                secure=bool(config.get("use_ssl")),
                connect_timeout=5,
                send_receive_timeout=15,
            )
            ver = self.client.command("SELECT version()")
            return {
                "connected": True,
                "db_type": self.db_type,
                "server_version": str(ver),
                "default_database": config.get("database") or "default",
            }
        except Exception as exc:
            raise RuntimeError(
                f"ClickHouse connection failed: {redact_secrets(str(exc), config.get('password'))}"
            ) from exc

    def list_databases(self) -> List[str]:
        if not self.client:
            raise ValueError("ClickHouse connection is not active.")
        res = self.client.query("SHOW DATABASES")
        sys_dbs = {"system", "INFORMATION_SCHEMA", "information_schema"}
        return [r[0] for r in res.result_rows if r[0] not in sys_dbs]

    def list_schemas(self, database: Optional[str] = None) -> List[str]:
        return [database or self.config.get("database") or "default"]

    def list_tables(self, database: Optional[str] = None, schema: Optional[str] = None) -> List[str]:
        if not self.client:
            raise ValueError("ClickHouse connection is not active.")
        db = validate_identifier(database or schema or self.config.get("database") or "default", "database")
        res = self.client.query(f"SHOW TABLES FROM {self._quote(db)}")
        return [r[0] for r in res.result_rows]

    def get_table_schema(
        self, table: str, database: Optional[str] = None, schema: Optional[str] = None
    ) -> Dict[str, Any]:
        if not self.client:
            raise ValueError("ClickHouse connection is not active.")
        db = validate_identifier(database or schema or self.config.get("database") or "default", "database")
        tbl = validate_identifier(table, "table")
        res = self.client.query(f"DESCRIBE TABLE {self._quote(db)}.{self._quote(tbl)}")
        return {
            "database": db,
            "schema": db,
            "table": tbl,
            "columns": [{"name": r[0], "type": r[1], "nullable": "Nullable" in str(r[1])} for r in res.result_rows],
        }

    def preview_table_data(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        if not self.client:
            raise ValueError("ClickHouse connection is not active.")
        safe_limit = max(1, min(int(limit or 25), 100))
        safe_offset = max(0, int(offset or 0))
        db = database or schema or self.config.get("database") or "default"
        q_ref = f"{self._quote(db)}.{self._quote(table)}"
        total = int(self.client.command(f"SELECT count() FROM {q_ref}"))
        res = self.client.query(
            f"SELECT * FROM {q_ref} LIMIT {safe_limit} OFFSET {safe_offset}",
            settings={"readonly": 1},
        )
        cols = list(res.column_names)
        rows = [{cols[i]: serialize_scalar(row[i]) for i in range(len(cols))} for row in res.result_rows]
        return {
            "database": db,
            "schema": db,
            "table": table,
            "columns": cols,
            "rows": rows,
            "returned_rows": len(rows),
            "total_rows": total,
            "limit": safe_limit,
            "offset": safe_offset,
        }

    def execute_readonly_query(
        self, query: str, database: Optional[str] = None, limit: int = 100
    ) -> Dict[str, Any]:
        if not self.client:
            raise ValueError("ClickHouse connection is not active.")
        safe_sql = validate_readonly_sql(query)
        safe_limit = max(1, min(int(limit or 100), 500))
        res = self.client.query(safe_sql, settings={"readonly": 1, "max_result_rows": safe_limit})
        cols = list(res.column_names)
        rows = [
            {cols[i]: serialize_scalar(row[i]) for i in range(len(cols))}
            for row in res.result_rows[:safe_limit]
        ]
        return {"columns": cols, "rows": rows, "returned_rows": len(rows)}

    def import_table(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        output_dir: Optional[str] = None,
        max_rows: Optional[int] = None,
    ) -> Dict[str, Any]:
        if not self.client:
            raise ValueError("ClickHouse connection is not active.")
        cap = min(int(max_rows or settings.MCP_MAX_IMPORT_ROWS), settings.MCP_MAX_IMPORT_ROWS)
        db = database or schema or self.config.get("database") or "default"
        q_ref = f"{self._quote(db)}.{self._quote(table)}"
        res = self.client.query(f"SELECT * FROM {q_ref} LIMIT {int(cap)}", settings={"readonly": 1})
        cols = list(res.column_names)
        rows = [{cols[i]: row[i] for i in range(len(cols))} for row in res.result_rows]
        return write_rows_via_polars(rows, cols, f"clickhouse_{db}_{table}.csv", output_dir=output_dir)

    def close(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None
