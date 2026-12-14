import datetime
import json
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

from app.config.config import settings
from app.mcp.adapters.base import BaseDatabaseAdapter, serialize_scalar, write_rows_via_polars
from app.mcp.security import redact_secrets, validate_identifier, validate_mongo_uri, validate_safe_host


class MongoDBAdapter(BaseDatabaseAdapter):
    db_type = "mongodb"

    def __init__(self):
        self.client = None
        self.default_database: Optional[str] = None

    @staticmethod
    def _serialize(v: Any) -> Any:
        from bson import ObjectId

        if isinstance(v, ObjectId):
            return str(v)
        return serialize_scalar(v)

    @staticmethod
    def _build_uri(cfg: Dict[str, Any]) -> str:
        if cfg.get("uri") and str(cfg["uri"]).strip():
            uri = validate_mongo_uri(str(cfg["uri"]))
            lower_uri = uri.lower()
            if "tlsallowinvalidcertificates=true" in lower_uri or "tlsinsecure=true" in lower_uri:
                raise ValueError("Insecure TLS options (tlsAllowInvalidCertificates/tlsInsecure) are not allowed.")
            return uri
        host = validate_safe_host(cfg.get("host") or "")
        port = int(cfg.get("port") or 27017)
        auth = ""
        if cfg.get("username"):
            auth = f"{quote_plus(cfg['username'])}:{quote_plus(cfg.get('password') or '')}@"
        db_part = f"/{cfg['database']}" if cfg.get("database") else ""
        tls_part = "?tls=true" if cfg.get("use_ssl") else ""
        return f"mongodb://{auth}{host}:{port}{db_part}{tls_part}"

    def connect(self, config: Dict[str, Any]) -> Dict[str, Any]:
        import pymongo

        self.default_database = config.get("database") or None
        try:
            uri = self._build_uri(config)
            self.client = pymongo.MongoClient(
                uri,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000,
                socketTimeoutMS=15000,
            )
            info = self.client.admin.command("ping")
            if info.get("ok") != 1:
                raise RuntimeError("MongoDB ping did not return ok=1")
            ver = self.client.server_info().get("version")
            return {
                "connected": True,
                "db_type": self.db_type,
                "server_version": ver,
                "default_database": self.default_database,
            }
        except Exception as exc:
            raise RuntimeError(
                f"MongoDB connection failed: {redact_secrets(str(exc), config.get('password'))}"
            ) from exc

    def list_databases(self) -> List[str]:
        if not self.client:
            raise ValueError("MongoDB connection is not active.")
        sys_dbs = {"admin", "local", "config"}
        try:
            return [d for d in self.client.list_database_names() if d not in sys_dbs]
        except Exception:
            return [self.default_database] if self.default_database else []

    def list_schemas(self, database: Optional[str] = None) -> List[str]:
        return ["collections"]

    def list_tables(self, database: Optional[str] = None, schema: Optional[str] = None) -> List[str]:
        if not self.client:
            raise ValueError("MongoDB connection is not active.")
        target_db = validate_identifier(database or self.default_database or "", "MongoDB database")
        cols = [c for c in self.client[target_db].list_collection_names() if not c.startswith("system.")]
        return sorted(cols)

    def get_table_schema(
        self, table: str, database: Optional[str] = None, schema: Optional[str] = None
    ) -> Dict[str, Any]:
        if not self.client:
            raise ValueError("MongoDB connection is not active.")
        target_db = validate_identifier(database or self.default_database or "", "MongoDB database")
        clean_col = validate_identifier(table, "MongoDB collection")
        coll = self.client[target_db][clean_col]
        sample_docs = list(coll.find({}, limit=100))
        field_types: Dict[str, set] = {}
        for doc in sample_docs:
            for k, v in doc.items():
                field_types.setdefault(k, set()).add(type(v).__name__)
        return {
            "database": target_db,
            "schema": "collections",
            "table": clean_col,
            "estimated_rows": coll.estimated_document_count(),
            "columns": [
                {"name": name, "type": ", ".join(sorted(types)), "nullable": True}
                for name, types in field_types.items()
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
        if not self.client:
            raise ValueError("MongoDB connection is not active.")
        safe_limit = max(1, min(int(limit or 25), 100))
        safe_offset = max(0, int(offset or 0))
        target_db = validate_identifier(database or self.default_database or "", "MongoDB database")
        clean_col = validate_identifier(table, "MongoDB collection")
        coll = self.client[target_db][clean_col]
        total = coll.estimated_document_count()
        docs = list(coll.find({}).skip(safe_offset).limit(safe_limit))

        cols: List[str] = []
        seen = set()
        for d in docs:
            for k in d.keys():
                if k not in seen:
                    seen.add(k)
                    cols.append(k)
        rows = [{k: self._serialize(d.get(k)) for k in cols} for d in docs]
        return {
            "database": target_db,
            "schema": "collections",
            "table": clean_col,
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
        """Accepts JSON object {'collection': '<name>', 'filter': {...}} for safe read-only find()."""
        if not self.client:
            raise ValueError("MongoDB connection is not active.")
        spec = json.loads(query)
        if not isinstance(spec, dict) or not spec.get("collection"):
            raise ValueError("MongoDB query must be JSON: {\"collection\": \"name\", \"filter\": {}}")
        target_db = validate_identifier(database or self.default_database or "", "MongoDB database")
        clean_col = validate_identifier(spec["collection"], "MongoDB collection")
        filt = spec.get("filter") or {}
        if not isinstance(filt, dict):
            raise ValueError("MongoDB filter must be a JSON object.")

        def _check_safe_filter(obj: Any, depth: int = 0) -> None:
            if depth > 8:
                raise ValueError("MongoDB filter nesting depth exceeds safe limit.")
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if str(k).lower() in {"$where", "$function", "$accumulator"}:
                        raise ValueError(f"Unsafe MongoDB operator '{k}' is forbidden in read-only mode.")
                    _check_safe_filter(v, depth + 1)
            elif isinstance(obj, list):
                for item in obj[:100]:
                    _check_safe_filter(item, depth + 1)

        _check_safe_filter(filt)
        safe_limit = max(1, min(int(limit or 100), 500))
        docs = list(self.client[target_db][clean_col].find(filt).limit(safe_limit))
        cols: List[str] = []
        seen = set()
        for d in docs:
            for k in d.keys():
                if k not in seen:
                    seen.add(k)
                    cols.append(k)
        rows = [{k: self._serialize(d.get(k)) for k in cols} for d in docs]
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
            raise ValueError("MongoDB connection is not active.")
        cap = min(int(max_rows or settings.MCP_MAX_IMPORT_ROWS), settings.MCP_MAX_IMPORT_ROWS)
        target_db = validate_identifier(database or self.default_database or "", "MongoDB database")
        clean_col = validate_identifier(table, "MongoDB collection")
        docs = list(self.client[target_db][clean_col].find({}).limit(cap))
        if not docs:
            raise ValueError(f"Collection '{clean_col}' is empty; cannot import 0 documents.")
        cols: List[str] = []
        seen = set()
        for d in docs:
            for k in d.keys():
                if k not in seen:
                    seen.add(k)
                    cols.append(k)
        rows = [{k: self._serialize(d.get(k)) for k in cols} for d in docs]
        return write_rows_via_polars(rows, cols, f"{target_db}_{clean_col}.csv", output_dir=output_dir)

    def close(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None


class RedisAdapter(BaseDatabaseAdapter):
    db_type = "redis"

    def __init__(self):
        self.client = None
        self.config: Dict[str, Any] = {}
        self.active_db: int = 0

    def _open(self, cfg: Dict[str, Any], db_index: Optional[int] = None):
        import redis

        host = validate_safe_host(cfg.get("host") or "localhost")
        port = int(cfg.get("port") or 6379)
        idx = int(db_index if db_index is not None else (cfg.get("db") or cfg.get("database") or 0))
        client = redis.Redis(
            host=host,
            port=port,
            password=cfg.get("password") or None,
            db=idx,
            ssl=bool(cfg.get("use_ssl")),
            socket_connect_timeout=5,
            socket_timeout=10,
            decode_responses=True,
        )
        client.ping()
        return client, idx

    def _ensure_conn(self, database: Optional[str] = None):
        if self.client is None:
            raise ValueError("Redis connection is not active.")
        if database is not None and str(database).isdigit():
            idx = int(database)
            if idx != self.active_db:
                self.close()
                self.client, self.active_db = self._open(self.config, db_index=idx)
        return self.client

    def connect(self, config: Dict[str, Any]) -> Dict[str, Any]:
        self.config = dict(config)
        try:
            self.client, self.active_db = self._open(self.config)
            info = self.client.info(section="server")
            return {
                "connected": True,
                "db_type": self.db_type,
                "server_version": info.get("redis_version"),
                "default_database": str(self.active_db),
            }
        except Exception as exc:
            raise RuntimeError(
                f"Redis connection failed: {redact_secrets(str(exc), config.get('password'))}"
            ) from exc

    def list_databases(self) -> List[str]:
        client = self._ensure_conn()
        info = client.info(section="keyspace")
        dbs = [k.replace("db", "") for k in info.keys() if k.startswith("db")]
        if str(self.active_db) not in dbs:
            dbs.insert(0, str(self.active_db))
        return dbs or ["0"]

    def list_schemas(self, database: Optional[str] = None) -> List[str]:
        return ["all_keys", "hash", "string", "list", "set", "zset"]

    def list_tables(self, database: Optional[str] = None, schema: Optional[str] = None) -> List[str]:
        client = self._ensure_conn(database=database)
        keys: List[str] = []
        cursor = 0
        while len(keys) < 200:
            cursor, batch = client.scan(cursor=cursor, count=100)
            for k in batch:
                if schema and schema != "all_keys":
                    if client.type(k) == schema:
                        keys.append(k)
                else:
                    keys.append(k)
            if cursor == 0:
                break
        tables = ["*"] + sorted(keys)
        return tables

    def _read_key_rows(self, client, key_name: str, limit: int = 100) -> Dict[str, Any]:
        if key_name == "*":
            keys: List[str] = []
            cursor = 0
            while len(keys) < limit:
                cursor, batch = client.scan(cursor=cursor, count=100)
                keys.extend(batch)
                if cursor == 0:
                    break
            keys = keys[:limit]
            # Batch type + ttl lookup via Redis pipeline when available (falls back cleanly for mocks)
            ktypes = None
            ttls = None
            try:
                pipe = client.pipeline(transaction=False)
                for k in keys:
                    pipe.type(k)
                    pipe.ttl(k)
                res = pipe.execute()
                if isinstance(res, list) and len(res) == 2 * len(keys):
                    ktypes = [res[2 * idx] for idx in range(len(keys))]
                    ttls = [res[2 * idx + 1] for idx in range(len(keys))]
            except Exception:
                ktypes = None
                ttls = None

            rows = []
            for idx, k in enumerate(keys):
                ktype = ktypes[idx] if ktypes is not None else client.type(k)
                ttl = ttls[idx] if ttls is not None else client.ttl(k)
                val: Any = None
                if ktype == "string":
                    val = client.get(k)
                elif ktype == "hash":
                    val = json.dumps(client.hgetall(k))
                elif ktype == "list":
                    val = json.dumps(client.lrange(k, 0, 20))
                elif ktype == "set":
                    try:
                        _, s_items = client.sscan(k, cursor=0, count=20)
                        val = json.dumps(list(s_items)[:20])
                    except Exception:
                        val = json.dumps(list(client.smembers(k))[:20])
                elif ktype == "zset":
                    val = json.dumps(client.zrange(k, 0, 20, withscores=True))
                rows.append({"key": k, "type": ktype, "ttl": ttl, "value": val})
            return {"columns": ["key", "type", "ttl", "value"], "rows": rows, "total_rows": client.dbsize()}

        ktype = client.type(key_name)
        if ktype == "hash":
            data = client.hgetall(key_name)
            rows = [{"field": fk, "value": fv} for fk, fv in list(data.items())[:limit]]
            return {"columns": ["field", "value"], "rows": rows, "total_rows": len(data)}
        if ktype == "list":
            items = client.lrange(key_name, 0, limit - 1)
            rows = [{"index": idx, "value": v} for idx, v in enumerate(items)]
            return {"columns": ["index", "value"], "rows": rows, "total_rows": client.llen(key_name)}
        if ktype == "set":
            items = list(client.smembers(key_name))
            rows = [{"member": v} for v in items[:limit]]
            return {"columns": ["member"], "rows": rows, "total_rows": len(items)}
        if ktype == "zset":
            items = client.zrange(key_name, 0, limit - 1, withscores=True)
            rows = [{"member": m, "score": s} for m, s in items]
            return {"columns": ["member", "score"], "rows": rows, "total_rows": client.zcard(key_name)}
        if ktype == "string":
            val = client.get(key_name)
            return {"columns": ["key", "value"], "rows": [{"key": key_name, "value": val}], "total_rows": 1}
        return {"columns": ["key", "type"], "rows": [{"key": key_name, "type": ktype}], "total_rows": 0}

    def get_table_schema(
        self, table: str, database: Optional[str] = None, schema: Optional[str] = None
    ) -> Dict[str, Any]:
        client = self._ensure_conn(database=database)
        data = self._read_key_rows(client, table, limit=10)
        return {
            "database": str(self.active_db),
            "schema": schema or "all_keys",
            "table": table,
            "estimated_rows": data["total_rows"],
            "columns": [{"name": c, "type": "string", "nullable": True} for c in data["columns"]],
        }

    def preview_table_data(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        client = self._ensure_conn(database=database)
        safe_limit = max(1, min(int(limit or 25), 100))
        data = self._read_key_rows(client, table, limit=safe_limit + int(offset or 0))
        sliced = data["rows"][int(offset or 0) : int(offset or 0) + safe_limit]
        return {
            "database": str(self.active_db),
            "schema": schema or "all_keys",
            "table": table,
            "columns": data["columns"],
            "rows": sliced,
            "returned_rows": len(sliced),
            "total_rows": data["total_rows"],
            "limit": safe_limit,
            "offset": int(offset or 0),
        }

    def execute_readonly_query(
        self, query: str, database: Optional[str] = None, limit: int = 100
    ) -> Dict[str, Any]:
        client = self._ensure_conn(database=database)
        parts = (query or "").strip().split()
        if not parts:
            raise ValueError("Redis command cannot be empty.")
        cmd = parts[0].upper()
        allowed = {"GET", "HGETALL", "LRANGE", "SMEMBERS", "ZRANGE", "SCAN", "TYPE", "TTL"}
        if cmd not in allowed:
            raise ValueError(f"Only read-only Redis commands ({', '.join(sorted(allowed))}) are allowed.")
        if cmd == "SCAN":
            pattern = parts[1] if len(parts) > 1 else "*"
            keys = []
            cursor = 0
            while len(keys) < min(limit, 100):
                cursor, batch = client.scan(cursor=cursor, match=pattern, count=100)
                keys.extend(batch)
                if cursor == 0:
                    break
            rows = [{"key": k, "type": client.type(k)} for k in keys[:limit]]
            return {"columns": ["key", "type"], "rows": rows, "returned_rows": len(rows)}
        if cmd == "GET" and len(parts) >= 2:
            val = client.get(parts[1])
            return {"columns": ["key", "value"], "rows": [{"key": parts[1], "value": val}], "returned_rows": 1}
        if cmd == "HGETALL" and len(parts) >= 2:
            data = client.hgetall(parts[1])
            rows = [{"field": fk, "value": fv} for fk, fv in data.items()]
            return {"columns": ["field", "value"], "rows": rows, "returned_rows": len(rows)}
        data = self._read_key_rows(client, parts[1] if len(parts) > 1 else "*", limit=min(limit, 100))
        return {"columns": data["columns"], "rows": data["rows"], "returned_rows": len(data["rows"])}

    def import_table(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        output_dir: Optional[str] = None,
        max_rows: Optional[int] = None,
    ) -> Dict[str, Any]:
        client = self._ensure_conn(database=database)
        cap = min(int(max_rows or 10000), settings.MCP_MAX_IMPORT_ROWS)
        data = self._read_key_rows(client, table, limit=cap)
        safe_name = "all_keys" if table == "*" else table.replace(":", "_")
        return write_rows_via_polars(
            data["rows"], data["columns"], f"redis_db{self.active_db}_{safe_name}.csv", output_dir=output_dir
        )

    def close(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None
