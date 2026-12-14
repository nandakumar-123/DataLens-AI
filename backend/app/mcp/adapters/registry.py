from typing import Any, Dict, List
from app.mcp.adapters.base import BaseDatabaseAdapter


PROVIDER_CATALOG: List[Dict[str, Any]] = [
    # SQL Databases
    {
        "id": "mysql",
        "name": "MySQL",
        "category": "SQL",
        "description": "Connect to your local or remote MySQL server.",
        "default_port": 3306,
        "supports_uri": False,
        "deployment": "local_or_remote",
    },
    {
        "id": "postgresql",
        "name": "PostgreSQL",
        "category": "SQL",
        "description": "Connect to PostgreSQL with schema & SSL support.",
        "default_port": 5432,
        "supports_uri": True,
        "deployment": "local_or_remote",
    },
    {
        "id": "sqlite",
        "name": "SQLite",
        "category": "SQL",
        "description": "Open a local SQLite (.db / .sqlite) database file.",
        "default_port": None,
        "supports_uri": False,
        "deployment": "local_file",
    },
    {
        "id": "mssql",
        "name": "Microsoft SQL Server",
        "category": "SQL",
        "description": "Connect via SQL or Windows authentication.",
        "default_port": 1433,
        "supports_uri": False,
        "deployment": "local_or_remote",
    },
    {
        "id": "mariadb",
        "name": "MariaDB",
        "category": "SQL",
        "description": "Connect to your MariaDB database server.",
        "default_port": 3306,
        "supports_uri": False,
        "deployment": "local_or_remote",
    },
    # NoSQL & Analytical Databases
    {
        "id": "mongodb",
        "name": "MongoDB",
        "category": "NoSQL & Analytical",
        "description": "Connect to MongoDB clusters via URI or host.",
        "default_port": 27017,
        "supports_uri": True,
        "deployment": "local_or_remote",
    },
    {
        "id": "redis",
        "name": "Redis",
        "category": "NoSQL & Analytical",
        "description": "Inspect Redis keys, hashes, lists, and structures.",
        "default_port": 6379,
        "supports_uri": False,
        "deployment": "local_or_remote",
    },
    {
        "id": "clickhouse",
        "name": "ClickHouse",
        "category": "NoSQL & Analytical",
        "description": "Query analytical ClickHouse tables at high speed.",
        "default_port": 8123,
        "supports_uri": False,
        "deployment": "local_or_remote",
    },
    {
        "id": "duckdb",
        "name": "DuckDB",
        "category": "NoSQL & Analytical",
        "description": "Query local .duckdb files or in-memory analytics.",
        "default_port": None,
        "supports_uri": False,
        "deployment": "local_file",
    },
    # Cloud PostgreSQL Services
    {
        "id": "supabase",
        "name": "Supabase",
        "category": "Cloud PostgreSQL",
        "description": "Connect to Supabase Postgres with SSL enforced.",
        "default_port": 5432,
        "supports_uri": True,
        "deployment": "remote_cloud",
    },
    {
        "id": "neon",
        "name": "Neon PostgreSQL",
        "category": "Cloud PostgreSQL",
        "description": "Connect to serverless Neon via URI or host.",
        "default_port": 5432,
        "supports_uri": True,
        "deployment": "remote_cloud",
    },
]

SUPPORTED_DB_TYPES = {p["id"] for p in PROVIDER_CATALOG}


def create_adapter(db_type: str) -> BaseDatabaseAdapter:
    """Lazy-instantiates the appropriate database adapter without importing unused drivers."""
    key = (db_type or "").lower().strip()
    if key == "mysql":
        from app.mcp.adapters.sql_adapters import MySQLAdapter
        return MySQLAdapter()
    if key == "mariadb":
        from app.mcp.adapters.sql_adapters import MariaDBAdapter
        return MariaDBAdapter()
    if key == "postgresql":
        from app.mcp.adapters.sql_adapters import PostgresAdapter
        return PostgresAdapter()
    if key == "supabase":
        from app.mcp.adapters.sql_adapters import SupabaseAdapter
        return SupabaseAdapter()
    if key == "neon":
        from app.mcp.adapters.sql_adapters import NeonAdapter
        return NeonAdapter()
    if key == "sqlite":
        from app.mcp.adapters.sql_adapters import SQLiteAdapter
        return SQLiteAdapter()
    if key == "mssql":
        from app.mcp.adapters.sql_adapters import MSSQLAdapter
        return MSSQLAdapter()
    if key == "clickhouse":
        from app.mcp.adapters.sql_adapters import ClickHouseAdapter
        return ClickHouseAdapter()
    if key == "duckdb":
        from app.mcp.adapters.sql_adapters import DuckDBAdapter
        return DuckDBAdapter()
    if key == "mongodb":
        from app.mcp.adapters.nosql_adapters import MongoDBAdapter
        return MongoDBAdapter()
    if key == "redis":
        from app.mcp.adapters.nosql_adapters import RedisAdapter
        return RedisAdapter()
    raise ValueError(f"Unsupported database type '{db_type}'.")
