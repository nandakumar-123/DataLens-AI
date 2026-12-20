import logging
import os
import re
from typing import Any, Iterable, List, Optional

import pandas as pd
from fastapi import HTTPException, UploadFile

from app.config.config import settings

logger = logging.getLogger("datalens.security")

_SAFE_NEGATIVE_NUMBER_RE = re.compile(r"^-\d+(?:\.\d+)?(?:[eE][+-]?\d+)?$")
_WINDOWS_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s'\"]+")
_POSIX_ABS_PATH_RE = re.compile(r"/(?:Users|home|var|etc|tmp|app|opt|root)/[^\s'\"]+")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralizes spreadsheet formula injection (CWE-1236) in string cells."""
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip(" ")
    if not stripped:
        return value
    if value[0] in _FORMULA_PREFIXES or stripped[0] in ("=", "+", "@", "\t", "\r"):
        if value[0] == "-" and _SAFE_NEGATIVE_NUMBER_RE.match(value.strip()):
            return value
        return "'" + value
    return value


def sanitize_dataframe_for_csv(df: pd.DataFrame) -> pd.DataFrame:
    """Returns a copy with string columns neutralized against spreadsheet formula injection."""
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_object_dtype(out[col]) or pd.api.types.is_string_dtype(out[col]):
            out[col] = out[col].map(sanitize_csv_cell)
    return out


def sanitize_download_filename(raw_name: Optional[str], fallback: str = "download") -> str:
    """Strips path separators, control chars, and quotes to prevent Content-Disposition injection."""
    base = os.path.basename((raw_name or fallback).replace("\\", "/"))
    cleaned = re.sub(r"[\x00-\x1f\x7f\"';/\\:*?<>|\r\n]+", "_", base).strip(" ._")
    if not cleaned:
        return fallback
    return cleaned[:120]


def get_allowed_data_roots(include_models: bool = False, include_temp: bool = False) -> List[str]:
    """Returns canonicalized directories permitted for session datasets and model artifacts."""
    roots: List[str] = [
        os.path.realpath(settings.UPLOAD_DIR),
        os.path.realpath(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data")),
    ]
    if include_models:
        roots.append(os.path.realpath("models"))
        roots.append(
            os.path.realpath(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "models"))
        )
    if include_temp:
        import tempfile
        roots.append(os.path.realpath(tempfile.gettempdir()))
    return list(dict.fromkeys(roots))


def ensure_path_within_roots(file_path: Optional[str], allowed_roots: Iterable[str]) -> str:
    """Verifies a file path stays strictly inside allowed canonical directories (prevents path traversal)."""
    if not file_path or "\x00" in file_path:
        raise HTTPException(status_code=403, detail="Invalid file path.")
    real_target = os.path.realpath(file_path)
    for root in allowed_roots:
        real_root = os.path.realpath(root)
        try:
            if os.path.commonpath([real_root, real_target]) == real_root:
                return real_target
        except ValueError:
            continue
    logger.warning("Blocked path outside allowed roots: %s", real_target)
    raise HTTPException(status_code=403, detail="Access to the requested file path is not permitted.")


async def read_upload_bounded(file: UploadFile, max_bytes: Optional[int] = None) -> bytes:
    """Streams an uploaded file in 1 MB chunks and rejects immediately if it exceeds max_bytes."""
    limit = max_bytes if max_bytes is not None else settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    chunks: List[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            mb_limit = max(1, round(limit / (1024 * 1024)))
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds maximum allowed size of {mb_limit} MB.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def redact_internal_paths(message: str) -> str:
    """Removes internal absolute filesystem paths from user-facing error strings."""
    cleaned = _WINDOWS_PATH_RE.sub("[path]", str(message or ""))
    cleaned = _POSIX_ABS_PATH_RE.sub("[path]", cleaned)
    return cleaned


def safe_internal_error(exc: Exception, context: str = "Operation failed") -> HTTPException:
    """Logs the full exception server-side and returns a generic HTTP 500 without leaking internals."""
    logger.exception("%s: %s", context, exc)
    return HTTPException(status_code=500, detail=f"{context}. Please retry or contact an administrator.")
