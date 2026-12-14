from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
import datetime
import decimal
import json
import os
import uuid
import polars as pl

from app.config.config import settings


def serialize_scalar(v: Any) -> Any:
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (bytes, bytearray, memoryview)):
        return bytes(v).decode("utf-8", errors="replace")
    if isinstance(v, (dict, list)):
        return json.dumps(v, default=str)
    return v


def write_rows_via_polars(
    rows: List[Dict[str, Any]],
    columns: List[str],
    original_filename: str,
    output_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Materializes tabular rows into a validated CSV file using Polars for high-speed
    type-safe serialization and null/column normalization before entering DataLens AI.
    """
    target_dir = output_dir or settings.UPLOAD_DIR
    os.makedirs(target_dir, exist_ok=True)
    out_path = os.path.join(target_dir, f"{uuid.uuid4()}.csv")

    if not rows:
        if not columns:
            raise ValueError("Cannot import an empty table with no columns.")
        df = pl.DataFrame({col: pl.Series(col, [], dtype=pl.Utf8) for col in columns})
    else:
        normalized = [{col: serialize_scalar(r.get(col)) for col in columns} for r in rows]
        df = pl.DataFrame(normalized, infer_schema_length=min(1000, len(normalized)))

    df.write_csv(out_path)
    null_counts = {col: int(df[col].null_count()) for col in df.columns}
    return {
        "file_path": out_path,
        "original_filename": original_filename,
        "rows_imported": df.height,
        "validated_rows": df.height,
        "columns": df.columns,
        "validated_columns": df.columns,
        "null_counts": null_counts,
        "dtypes": {col: str(dtype) for col, dtype in zip(df.columns, df.dtypes)},
        "file_size_bytes": os.path.getsize(out_path),
    }


class BaseDatabaseAdapter(ABC):
    """Unified adapter interface implemented by all 11 DataLens AI database connectors."""

    db_type: str = ""

    @abstractmethod
    def connect(self, config: Dict[str, Any]) -> Dict[str, Any]:
        ...

    @abstractmethod
    def list_databases(self) -> List[str]:
        ...

    def list_schemas(self, database: Optional[str] = None) -> List[str]:
        return ["default"]

    @abstractmethod
    def list_tables(self, database: Optional[str] = None, schema: Optional[str] = None) -> List[str]:
        ...

    @abstractmethod
    def get_table_schema(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
    ) -> Dict[str, Any]:
        ...

    @abstractmethod
    def preview_table_data(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        ...

    def get_table_statistics(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
    ) -> Dict[str, Any]:
        schema_info = self.get_table_schema(table, database=database, schema=schema)
        preview = self.preview_table_data(table, database=database, schema=schema, limit=25, offset=0)
        return {
            "database": database,
            "schema": schema,
            "table": table,
            "total_rows": preview.get("total_rows"),
            "column_count": len(schema_info.get("columns", [])),
            "columns": schema_info.get("columns", []),
            "sample_size": preview.get("returned_rows", 0),
        }

    @abstractmethod
    def execute_readonly_query(
        self,
        query: str,
        database: Optional[str] = None,
        limit: int = 100,
    ) -> Dict[str, Any]:
        ...

    @abstractmethod
    def import_table(
        self,
        table: str,
        database: Optional[str] = None,
        schema: Optional[str] = None,
        output_dir: Optional[str] = None,
        max_rows: Optional[int] = None,
    ) -> Dict[str, Any]:
        ...

    @abstractmethod
    def close(self) -> None:
        ...
