import ipaddress
import os
import re
import socket
import threading
import time
from typing import Dict, Optional, Tuple
from urllib.parse import urlparse


_BLOCKED_HOSTNAMES = {
    "metadata.google.internal",
    "metadata.azure.internal",
    "metadata",
    "169.254.169.254",
    "100.100.100.200",
}

_LOCAL_FAST_HOSTS = {"localhost", "127.0.0.1", "::1"}
_DNS_CACHE: Dict[str, Tuple[float, list]] = {}
_DNS_LOCK = threading.Lock()
_DNS_TTL_SEC = 300.0

_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_.\-$:* ]{1,128}$")
_SQL_BLOCK_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
_SQL_LINE_COMMENT_RE = re.compile(r"--[^\r\n]*")

# Destructive SQL keywords and file/network/sleep functions forbidden in execute_readonly_query
_FORBIDDEN_SQL_RE = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|TRUNCATE|CREATE|REPLACE|MERGE|GRANT|REVOKE|EXEC|EXECUTE|CALL|ATTACH|DETACH|COPY|INSTALL|LOAD|VACUUM|REINDEX|PRAGMA\s+.*=|PRAGMA\s+\w+\s*\((?!\s*['\"]?[A-Za-z0-9_.\- ]+['\"]?\s*\))|LOAD_FILE|INTO\s+OUTFILE|INTO\s+DUMPFILE|LOAD\s+DATA|XP_CMDSHELL|OPENROWSET|OPENDATASOURCE|PG_READ_FILE|PG_LS_DIR|PG_SLEEP|BENCHMARK|WAITFOR|READ_CSV|READ_CSV_AUTO|READ_PARQUET|READ_JSON|READ_TEXT|READ_BLOB|SQLITE_SCAN|POSTGRES_SCAN|MYSQL_SCAN|PARQUET_SCAN|CSV_SCAN|GLOB|DUCKDB_SECRETS)\b",
    re.IGNORECASE,
)


def _check_ip_safe(ip_obj: ipaddress._BaseAddress, allow_private: bool = True) -> None:
    check_ip = getattr(ip_obj, "ipv4_mapped", None) or ip_obj
    if check_ip.is_link_local or check_ip.is_multicast or check_ip.is_unspecified:
        raise ValueError("Access to link-local, multicast, or unspecified IP addresses is not permitted.")
    if str(check_ip).lower() in {"169.254.169.254", "100.100.100.200", "fd00:ec2::254"}:
        raise ValueError("Access to cloud metadata IP addresses is not permitted.")
    if not allow_private and (check_ip.is_loopback or check_ip.is_private or check_ip.is_reserved):
        raise ValueError("Access to loopback, private, or reserved IP addresses is not permitted.")


def validate_safe_host(host: str, resolve_dns: bool = True, allow_private: bool = True) -> str:
    """Reject cloud-metadata / link-local hosts (and loopback/private hosts when allow_private=False)."""
    clean = (host or "").strip()
    if not clean:
        raise ValueError("Database host is required.")
    lower = clean.lower()
    if lower in _BLOCKED_HOSTNAMES:
        raise ValueError("Access to metadata or restricted hostnames is not permitted.")
    if lower in _LOCAL_FAST_HOSTS:
        if not allow_private:
            raise ValueError("Access to loopback or localhost addresses is not permitted.")
        return clean

    ip_obj = None
    try:
        ip_obj = ipaddress.ip_address(clean)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        _check_ip_safe(ip_obj, allow_private=allow_private)
    elif resolve_dns:
        now = time.monotonic()
        with _DNS_LOCK:
            cached = _DNS_CACHE.get(lower)
            if cached and (now - cached[0]) < _DNS_TTL_SEC:
                resolved_ips = cached[1]
            else:
                resolved_ips = []
        if not resolved_ips:
            try:
                infos = socket.getaddrinfo(clean, None)
                resolved_ips = list({info[4][0].split("%")[0] for info in infos if info and info[4]})
                with _DNS_LOCK:
                    if len(_DNS_CACHE) >= 1024:
                        _DNS_CACHE.clear()
                    _DNS_CACHE[lower] = (now, resolved_ips)
            except socket.gaierror:
                resolved_ips = []
        for ip_str in resolved_ips:
            try:
                _check_ip_safe(ipaddress.ip_address(ip_str), allow_private=allow_private)
            except ValueError as exc:
                if "not permitted" in str(exc):
                    raise
    return clean


def validate_mongo_uri(uri: str) -> str:
    """Validate MongoDB URI scheme and host safety without logging credentials."""
    clean = (uri or "").strip()
    if not (clean.startswith("mongodb://") or clean.startswith("mongodb+srv://")):
        raise ValueError("MongoDB URI must start with 'mongodb://' or 'mongodb+srv://'.")
    parsed = urlparse(clean)
    if not parsed.hostname:
        raise ValueError("MongoDB URI must contain a valid hostname.")
    validate_safe_host(parsed.hostname, resolve_dns=not clean.startswith("mongodb+srv://"))
    return clean


def validate_postgres_uri(uri: str) -> str:
    """Validate PostgreSQL / Supabase / Neon connection URI."""
    clean = (uri or "").strip()
    if not (clean.startswith("postgresql://") or clean.startswith("postgres://")):
        raise ValueError("PostgreSQL URI must start with 'postgresql://' or 'postgres://'.")
    parsed = urlparse(clean)
    if not parsed.hostname:
        raise ValueError("PostgreSQL URI must contain a valid hostname.")
    validate_safe_host(parsed.hostname)
    return clean


def validate_local_db_path(file_path: str, allow_memory: bool = False) -> str:
    """Validate local SQLite / DuckDB file paths safely."""
    clean = (file_path or "").strip()
    if not clean:
        raise ValueError("Database file path is required.")
    if allow_memory and clean == ":memory:":
        return clean
    if "\x00" in clean:
        raise ValueError("Invalid null byte in database file path.")
    normalized = os.path.abspath(clean)
    ext = os.path.splitext(normalized)[1].lower()
    if ext not in {".db", ".sqlite", ".sqlite3", ".duckdb"}:
        raise ValueError("Only .db, .sqlite, .sqlite3, or .duckdb files are permitted.")
    if os.path.basename(normalized).lower() == "datalens.db":
        raise ValueError("Access to the application's internal system database is not permitted.")
    if not os.path.exists(normalized):
        raise ValueError(f"Database file not found: {clean}")
    if not os.path.isfile(normalized):
        raise ValueError(f"Database path is not a regular file: {clean}")
    return normalized


def validate_identifier(name: str, kind: str = "identifier") -> str:
    """Strict allowlist validation for database, schema, table, or collection names."""
    clean = (name or "").strip()
    if not clean or not _IDENTIFIER_RE.match(clean):
        raise ValueError(f"Invalid {kind} name: '{name}'.")
    return clean


def validate_readonly_sql(query: str) -> str:
    """Enforce strictly read-only SQL queries (SELECT, WITH, SHOW, DESCRIBE, EXPLAIN)."""
    clean = (query or "").strip().rstrip(";")
    if not clean:
        raise ValueError("Query cannot be empty.")
    stripped = _SQL_BLOCK_COMMENT_RE.sub(" ", clean)
    stripped = _SQL_LINE_COMMENT_RE.sub(" ", stripped).strip()
    if ";" in stripped:
        raise ValueError("Multiple SQL statements are not allowed in read-only execution.")
    if _FORBIDDEN_SQL_RE.search(stripped):
        raise ValueError("Destructive, write, or file-access SQL operations are forbidden in read-only mode.")
    upper = stripped.lstrip("(").upper()
    if upper.startswith("PRAGMA"):
        if not re.match(
            r"^PRAGMA\s+(TABLE_INFO|INDEX_LIST|FOREIGN_KEY_LIST|DATABASE_LIST|COLLATION_LIST)\b",
            upper,
        ):
            raise ValueError("Only read-only metadata PRAGMA queries are allowed.")
    elif not upper.startswith(("SELECT", "WITH", "SHOW", "DESCRIBE", "DESC", "EXPLAIN")):
        raise ValueError("Only read-only SELECT, WITH, SHOW, DESCRIBE, or EXPLAIN queries are allowed.")
    return clean


def redact_secrets(message: str, secret: Optional[str] = None) -> str:
    """Scrub passwords and connection URI credentials from error messages before returning or logging."""
    text = str(message or "")
    if secret and len(secret) >= 3:
        text = text.replace(secret, "***")
    text = re.sub(
        r"((?:mongodb(?:\+srv)?|postgres(?:ql)?|mysql|mariadb|redis(?:s)?|clickhouse)://[^:/@\s]+:)([^@\s]+)(@)",
        r"\1***\3",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"(PWD|Password)=([^;]+)", r"\1=***", text, flags=re.IGNORECASE)
    return text
