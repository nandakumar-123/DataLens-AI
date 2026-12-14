from collections import OrderedDict
import math
import os
import threading
from typing import Any, Dict, Tuple
import numpy as np
import pandas as pd
import polars as pl

_PROFILE_CACHE_LOCK = threading.Lock()
_PROFILE_CACHE: "OrderedDict[Tuple[str, int, int], Dict[str, Any]]" = OrderedDict()
_PROFILE_CACHE_MAX = 256


def _profile_via_polars(file_path: str, original_filename: str) -> Dict[str, Any]:
    """High-speed multithreaded Rust Polars profiler for standard UTF-8 CSV files."""
    pl_df = pl.read_csv(file_path, infer_schema_length=2000, ignore_errors=False)
    row_count = pl_df.height
    col_count = pl_df.width
    duplicate_count = max(0, row_count - pl_df.n_unique()) if row_count <= 250000 else 0

    columns_metadata = []
    num_cols = 0
    cat_cols = 0
    date_cols = 0

    for col in pl_df.columns:
        s = pl_df[col]
        dtype = str(s.dtype)
        missing_count = int(s.null_count())
        unique_count = int(s.n_unique()) - (1 if missing_count > 0 else 0)
        unique_count = max(0, unique_count)
        unique_ratio = unique_count / row_count if row_count > 0 else 0.0
        col_lower = col.lower()
        is_possible_key = bool(
            unique_ratio > 0.9 and any(k in col_lower for k in ("id", "key", "uuid", "code"))
        )

        stats: Dict[str, Any] = {}
        if s.dtype.is_numeric():
            inferred_type = "numerical"
            num_cols += 1
            if row_count > missing_count:
                mn = s.min()
                mx = s.max()
                mean_v = s.mean()
                med_v = s.median()
                stats = {
                    "min": float(mn) if mn is not None else None,
                    "max": float(mx) if mx is not None else None,
                    "mean": float(mean_v) if mean_v is not None else None,
                    "median": float(med_v) if med_v is not None else None,
                }
        elif s.dtype in (pl.Date, pl.Datetime, pl.Time):
            inferred_type = "datetime"
            date_cols += 1
        elif s.dtype == pl.Boolean:
            # Matches pandas behavior where bool is is_numeric_dtype or categorical
            inferred_type = "numerical"
            num_cols += 1
        else:
            inferred_type = "categorical"
            cat_cols += 1

        columns_metadata.append({
            "name": col,
            "pandas_type": dtype,
            "inferred_type": inferred_type,
            "missing_count": missing_count,
            "unique_count": unique_count,
            "is_possible_key": is_possible_key,
            "stats": stats,
        })

    preview = pl_df.head(2).to_dicts() if row_count > 0 else []
    return sanitize_for_json({
        "filename": original_filename,
        "row_count": row_count,
        "col_count": col_count,
        "duplicate_count": duplicate_count,
        "numerical_columns": num_cols,
        "categorical_columns": cat_cols,
        "datetime_columns": date_cols,
        "columns": columns_metadata,
        "preview": preview,
    })


def profile_dataset(file_path: str, original_filename: str) -> Dict[str, Any]:
    """
    Profiles a dataset with file-mtime LRU caching and Polars acceleration for fast CSV scans,
    falling back seamlessly to Pandas for complex/non-CSV tabular formats.
    """
    ext = os.path.splitext(original_filename)[1].lower()
    abs_path = os.path.abspath(file_path)

    cache_key = None
    try:
        st = os.stat(abs_path)
        cache_key = (abs_path, int(st.st_mtime_ns), int(st.st_size))
        with _PROFILE_CACHE_LOCK:
            cached = _PROFILE_CACHE.get(cache_key)
            if cached is not None:
                _PROFILE_CACHE.move_to_end(cache_key)
                return cached
    except OSError:
        cache_key = None

    try:
        from app.tools.file_validation import SUPPORTED_TABULAR_EXTENSIONS, load_tabular_file

        result = None
        if ext in SUPPORTED_TABULAR_EXTENSIONS:
            try:
                result = _profile_via_polars(abs_path, original_filename)
            except Exception:
                result = None

        if result is None:
            if ext == ".csv":
                df = pd.read_csv(abs_path, low_memory=False)
            elif ext in SUPPORTED_TABULAR_EXTENSIONS:
                try:
                    df = pd.read_csv(abs_path, low_memory=False)
                except Exception:
                    df = load_tabular_file(abs_path, original_filename)
            else:
                raise ValueError(f"Unsupported extension for profiling: {ext}")

            row_count = len(df)
            col_count = len(df.columns)
            duplicate_count = int(df.duplicated().sum()) if row_count <= 250000 else 0

            columns_metadata = []
            num_cols = 0
            cat_cols = 0
            date_cols = 0

            for col in df.columns:
                col_data = df[col]
                dtype = str(col_data.dtype)
                missing_count = int(col_data.isna().sum())
                unique_count = int(col_data.nunique(dropna=True))
                unique_ratio = unique_count / row_count if row_count > 0 else 0
                is_possible_key = bool(
                    unique_ratio > 0.9 and any(k in str(col).lower() for k in ("id", "key", "uuid", "code"))
                )

                inferred_type = "categorical"
                stats = {}

                if pd.api.types.is_numeric_dtype(col_data):
                    inferred_type = "numerical"
                    num_cols += 1
                    if row_count > missing_count:
                        stats = {
                            "min": float(col_data.min()) if not pd.isna(col_data.min()) else None,
                            "max": float(col_data.max()) if not pd.isna(col_data.max()) else None,
                            "mean": float(col_data.mean()) if not pd.isna(col_data.mean()) else None,
                            "median": float(col_data.median()) if not pd.isna(col_data.median()) else None,
                        }
                elif pd.api.types.is_datetime64_any_dtype(col_data):
                    inferred_type = "datetime"
                    date_cols += 1
                else:
                    inferred_type = "categorical"
                    cat_cols += 1

                columns_metadata.append({
                    "name": col,
                    "pandas_type": dtype,
                    "inferred_type": inferred_type,
                    "missing_count": missing_count,
                    "unique_count": unique_count,
                    "is_possible_key": is_possible_key,
                    "stats": stats,
                })

            result = sanitize_for_json({
                "filename": original_filename,
                "row_count": row_count,
                "col_count": col_count,
                "duplicate_count": duplicate_count,
                "numerical_columns": num_cols,
                "categorical_columns": cat_cols,
                "datetime_columns": date_cols,
                "columns": columns_metadata,
                "preview": df.head(2).to_dict(orient="records") if row_count > 0 else [],
            })

        if cache_key is not None:
            with _PROFILE_CACHE_LOCK:
                _PROFILE_CACHE[cache_key] = result
                _PROFILE_CACHE.move_to_end(cache_key)
                while len(_PROFILE_CACHE) > _PROFILE_CACHE_MAX:
                    _PROFILE_CACHE.popitem(last=False)

        return result

    except Exception as e:
        raise RuntimeError(f"Failed to profile dataset {original_filename}: {str(e)}")


def sanitize_for_json(obj: Any) -> Any:
    """
    Recursively sanitizes an object for JSON serialization,
    converting NaN/Infinity to None and NumPy scalars to Python native types.
    """
    if isinstance(obj, dict):
        return {k: sanitize_for_json(v) for k, v in obj.items()}
    elif isinstance(obj, list) or isinstance(obj, tuple):
        return [sanitize_for_json(v) for v in obj]
    elif isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    elif pd.isna(obj):
        return None
    elif hasattr(obj, "item"):
        val = obj.item()
        if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
            return None
        return val
    return obj
