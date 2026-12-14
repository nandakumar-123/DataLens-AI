import csv
import io
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import polars as pl

from app.config.config import settings

SUPPORTED_TABULAR_EXTENSIONS = {".csv", ".xlsx", ".xls", ".json", ".parquet", ".txt"}

VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv", ".wmv", ".m4v", ".mpeg", ".mpg", ".3gp"
}
AUDIO_EXTENSIONS = {
    ".mp3", ".wav", ".ogg", ".flac", ".aac", ".m4a", ".wma", ".opus", ".aiff"
}

EXECUTABLE_EXTENSIONS = {
    ".exe", ".dll", ".bat", ".cmd", ".ps1", ".sh", ".msi", ".com", ".scr", ".vbs", ".jar", ".app", ".bin", ".elf"
}

_SENSITIVE_COL_RE = re.compile(
    r"(password|passwd|pwd|secret|token|api_key|apikey|ssn|social_security|aadhaar|aadhar|pan_card|credit_card|card_number|cvv|pin|dob|birth|salary|income|medical|diagnosis|patient|email|phone|mobile|address|ip_address)",
    re.IGNORECASE,
)
_EMAIL_VAL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_CARD_VAL_RE = re.compile(r"^(?:\d[ -]*?){13,19}$")


def detect_media_type(filename: str, mime_type: Optional[str] = None) -> Optional[str]:
    ext = os.path.splitext(filename or "")[1].lower()
    mime = (mime_type or "").lower()
    if ext in VIDEO_EXTENSIONS or mime.startswith("video/"):
        return "video"
    if ext in AUDIO_EXTENSIONS or mime.startswith("audio/"):
        return "audio"
    return None


def _has_executable_signature(content: bytes, ext: str) -> Optional[str]:
    if ext in EXECUTABLE_EXTENSIONS:
        return f"Executable or script file extension '{ext}' is not allowed."
    if len(content) >= 2 and content[:2] == b"MZ":
        return "Windows PE executable content (MZ header) detected."
    if len(content) >= 4 and content[:4] == b"\x7fELF":
        return "ELF executable binary content detected."
    if len(content) >= 4 and content[:4] in (b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe"):
        return "Mach-O executable binary content detected."
    if len(content) >= 4 and content[:4] == b"\xca\xfe\xba\xbe":
        return "Compiled Java/Mach-O binary content detected."
    if ext in {".csv", ".txt", ".json"}:
        head = content[:256].lstrip()
        if head.startswith(b"#!") or head.lower().startswith((b"<script", b"<?php")):
            return "Executable script or active markup detected inside text dataset."
    return None


def _detect_txt_delimiter(sample_text: str) -> str:
    try:
        dialect = csv.Sniffer().sniff(sample_text, delimiters="\t,;|")
        return dialect.delimiter
    except Exception:
        first_line = sample_text.splitlines()[0] if sample_text.splitlines() else ""
        for delim in ("\t", "|", ";", ","):
            if delim in first_line:
                return delim
        return ","


def parse_tabular_bytes(content: bytes, filename: str) -> pd.DataFrame:
    """
    Strictly validates and parses CSV, XLSX, XLS, JSON, Parquet, or TXT bytes into a pandas DataFrame.
    Raises ValueError with an explicit, user-safe message if corrupted, password-protected, or unreadable.
    """
    ext = os.path.splitext(filename or "")[1].lower()

    if ext == ".csv":
        if b"\x00" in content[:4096]:
            raise ValueError("File appears to contain binary NUL bytes and is not a valid CSV.")
        text = None
        for enc in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                text = content.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("CSV encoding could not be decoded as UTF-8 or Latin-1.")
        return pd.read_csv(io.StringIO(text), low_memory=False)

    if ext == ".txt":
        if b"\x00" in content[:4096]:
            raise ValueError("File appears to contain binary NUL bytes and is not a valid text dataset.")
        text = None
        for enc in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                text = content.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None or not text.strip():
            raise ValueError("TXT dataset is empty or unreadable.")
        delim = _detect_txt_delimiter(text[:4096])
        return pd.read_csv(io.StringIO(text), sep=delim, low_memory=False)

    if ext == ".xlsx":
        if content.startswith(b"\xd0\xcf\x11\xe0"):
            raise ValueError("XLSX workbook appears to be password-protected or encrypted.")
        if not content.startswith(b"PK\x03\x04"):
            raise ValueError("File is not a valid XLSX archive (corrupted or mismatched format).")
        try:
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            try:
                ws = wb.active
                rows_iter = ws.iter_rows(values_only=True)
                header_row = next(rows_iter, None)
                if header_row is None:
                    return pd.DataFrame()
                # Normalize header names (strip None/duplicate blanks like pandas does)
                raw_cols = [
                    str(c).strip() if (c is not None and str(c).strip() != "") else f"Unnamed: {idx}"
                    for idx, c in enumerate(header_row)
                ]
                data_rows = []
                for row in rows_iter:
                    if row is None or all(v is None for v in row):
                        continue
                    data_rows.append(row[:len(raw_cols)] if len(row) >= len(raw_cols) else tuple(row) + (None,) * (len(raw_cols) - len(row)))
                return pd.DataFrame(data_rows, columns=raw_cols)
            finally:
                wb.close()
        except Exception as exc:
            msg = str(exc).lower()
            if "encrypt" in msg or "password" in msg:
                raise ValueError("XLSX workbook is password-protected.") from exc
            raise ValueError(f"XLSX workbook is corrupted or unreadable: {exc}") from exc

    if ext == ".xls":
        if not content.startswith(b"\xd0\xcf\x11\xe0"):
            raise ValueError("File is not a valid XLS workbook (corrupted or mismatched format).")
        try:
            import xlrd  # noqa: F401
        except ImportError as exc:
            raise ValueError("Legacy .xls format requires the xlrd package. Please save as .xlsx or .csv and retry.") from exc
        try:
            return pd.read_excel(io.BytesIO(content))
        except Exception as exc:
            msg = str(exc).lower()
            if "encrypt" in msg or "password" in msg or "workbook is encrypted" in msg:
                raise ValueError("XLS workbook is password-protected.") from exc
            raise ValueError(f"XLS workbook is corrupted or unreadable: {exc}") from exc

    if ext == ".json":
        try:
            raw_text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("JSON file must be UTF-8 encoded.") from exc
        try:
            parsed = json.loads(raw_text)
            if isinstance(parsed, list):
                return pd.json_normalize(parsed)
            if isinstance(parsed, dict):
                # Support {"data": [...]} or {"records": [...]} or column-oriented dict
                for key in ("data", "records", "rows", "items"):
                    if isinstance(parsed.get(key), list):
                        return pd.json_normalize(parsed[key])
                return pd.DataFrame(parsed)
            raise ValueError("JSON root must be an array of records or an object.")
        except json.JSONDecodeError:
            # Try NDJSON (JSON Lines)
            try:
                return pd.read_json(io.StringIO(raw_text), lines=True)
            except Exception as exc:
                raise ValueError(f"Invalid or corrupted JSON dataset: {exc}") from exc

    if ext == ".parquet":
        if len(content) < 8 or not (content.startswith(b"PAR1") and content.endswith(b"PAR1")):
            raise ValueError("File does not have valid Parquet (PAR1) header/footer magic bytes.")
        try:
            pl_df = pl.read_parquet(io.BytesIO(content))
            return pd.DataFrame(pl_df.to_dicts(), columns=pl_df.columns)
        except Exception as exc:
            raise ValueError(f"Parquet file is corrupted or unreadable: {exc}") from exc

    raise ValueError(f"Unsupported file format '{ext}'.")


def load_tabular_file(file_path: str, original_filename: Optional[str] = None) -> pd.DataFrame:
    """Loads any supported tabular dataset from disk."""
    name = original_filename or file_path
    with open(file_path, "rb") as f:
        content = f.read()
    return parse_tabular_bytes(content, name)


def detect_sensitive_columns(df: pd.DataFrame) -> List[str]:
    sensitive: List[str] = []
    sample = df.head(25)
    for col in df.columns:
        col_str = str(col)
        if _SENSITIVE_COL_RE.search(col_str):
            sensitive.append(col_str)
            continue
        if col in sample.columns and sample[col].dtype == object:
            vals = sample[col].dropna().astype(str).head(10).tolist()
            if any(_EMAIL_VAL_RE.match(v.strip()) or _CARD_VAL_RE.match(v.strip()) for v in vals):
                sensitive.append(col_str)
    return sensitive


def validate_dataset_bytes(
    content: bytes,
    filename: str,
    mime_type: Optional[str] = None,
) -> Tuple[Dict[str, Any], Optional[pd.DataFrame]]:
    """
    Runs the full 8-point File Upload Validation & Warning Checklist on raw file bytes.
    Returns (validation_report, parsed_dataframe_or_None).
    """
    ext = os.path.splitext(filename or "")[1].lower()
    file_size = len(content)
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    media_type = detect_media_type(filename, mime_type)
    media_warning: Optional[str] = None
    if media_type == "video":
        media_warning = (
            f"'{filename}' is a video file. Video files require dedicated media-processing support "
            "and cannot be treated as ordinary tabular datasets."
        )
    elif media_type == "audio":
        media_warning = (
            f"'{filename}' is an audio file. Audio files require dedicated media-processing support "
            "and cannot be treated as ordinary tabular datasets."
        )

    exec_err = _has_executable_signature(content, ext)
    format_ok = ext in SUPPORTED_TABULAR_EXTENSIONS and media_type is None
    size_ok = 0 < file_size <= max_bytes

    df: Optional[pd.DataFrame] = None
    parse_err: Optional[str] = None

    if format_ok and size_ok and not exec_err:
        try:
            df = parse_tabular_bytes(content, filename)
        except Exception as exc:
            parse_err = str(exc)

    readable_ok = df is not None and len(df) > 0 and len(df.columns) > 0
    if df is not None and not readable_ok and not parse_err:
        parse_err = "Dataset contains 0 rows or 0 columns."

    detected_columns: List[Dict[str, str]] = []
    schema_status = "fail"
    schema_msg = "Column names and data types could not be detected."
    sensitive_cols: List[str] = []

    if df is not None and len(df.columns) > 0:
        detected_columns = [
            {"name": str(col), "type": str(df[col].dtype)} for col in df.columns
        ]
        unnamed_count = sum(1 for col in df.columns if str(col).startswith("Unnamed:"))
        if unnamed_count == len(df.columns):
            schema_status = "warn"
            schema_msg = "Only generic 'Unnamed' column headers detected; check file header row."
        else:
            schema_status = "pass"
            schema_msg = f"Detected {len(detected_columns)} column(s) and data types."
        sensitive_cols = detect_sensitive_columns(df)

    checklist = [
        {
            "id": "supported_format",
            "label": "Supported file format (CSV, XLSX, XLS, JSON, Parquet, TXT)",
            "status": "pass" if format_ok else "fail",
            "message": (
                f"Format '{ext}' is supported."
                if format_ok
                else (media_warning or f"Unsupported format '{ext or 'unknown'}'. Allowed: CSV, XLSX, XLS, JSON, Parquet, TXT.")
            ),
        },
        {
            "id": "not_corrupted_or_encrypted",
            "label": "File is not corrupted or password-protected",
            "status": "pass" if (format_ok and size_ok and not exec_err and parse_err is None) else "fail",
            "message": (
                "File structure verified without corruption or encryption."
                if (format_ok and size_ok and not exec_err and parse_err is None)
                else (parse_err or "Cannot verify file integrity until format, size, and safety checks pass.")
            ),
        },
        {
            "id": "within_size_limit",
            "label": "File size is within the allowed limit",
            "status": "pass" if size_ok else "fail",
            "message": (
                f"File size ({file_size / (1024 * 1024):.2f} MB) is within the {settings.MAX_UPLOAD_SIZE_MB} MB limit."
                if size_ok
                else ("File is empty (0 bytes)." if file_size == 0 else f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.")
            ),
        },
        {
            "id": "readable_data",
            "label": "Dataset contains readable data",
            "status": "pass" if readable_ok else "fail",
            "message": (
                f"Readable dataset with {len(df)} rows and {len(df.columns)} columns."
                if readable_ok and df is not None
                else (parse_err or "No readable tabular rows found.")
            ),
        },
        {
            "id": "schema_detected",
            "label": "Column names and data types can be detected",
            "status": schema_status,
            "message": schema_msg,
        },
        {
            "id": "safe_content",
            "label": "No unsupported or executable file content",
            "status": "pass" if (not exec_err and media_type is None) else "fail",
            "message": (
                "No executable headers or unsafe script signatures found."
                if (not exec_err and media_type is None)
                else (exec_err or media_warning or "Unsupported binary/media content.")
            ),
        },
        {
            "id": "upload_permission",
            "label": "User has permission to upload and process the data",
            "status": "pending_confirmation",
            "message": "Confirm authorization before uploading or processing this dataset.",
        },
        {
            "id": "sensitive_data_check",
            "label": "Sensitive or confidential information is handled appropriately",
            "status": "warn" if sensitive_cols else "pass",
            "message": (
                f"Potential sensitive/PII columns detected: {', '.join(sensitive_cols[:8])}. Confirm proper handling."
                if sensitive_cols
                else "No obvious PII/secret column names detected; verify confidentiality compliance."
            ),
        },
    ]

    can_proceed = (
        format_ok
        and size_ok
        and exec_err is None
        and parse_err is None
        and readable_ok
        and schema_status in ("pass", "warn")
    )

    if not can_proceed:
        overall_status = "error"
    elif sensitive_cols or schema_status == "warn":
        overall_status = "warning"
    else:
        overall_status = "valid"

    report = {
        "filename": filename,
        "extension": ext,
        "file_size_bytes": file_size,
        "is_media": media_type is not None,
        "media_type": media_type,
        "media_warning": media_warning,
        "can_proceed": can_proceed,
        "overall_status": overall_status,
        "summary": {
            "rows": int(len(df)) if df is not None else 0,
            "columns": int(len(df.columns)) if df is not None else 0,
            "detected_columns": detected_columns,
            "sensitive_columns": sensitive_cols,
        },
        "checklist": checklist,
    }
    return report, df
