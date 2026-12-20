import asyncio
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, Request, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session, selectinload
import io
from typing import List, Optional
import os
import re
import subprocess
import sys
import uuid
import mimetypes

from app.database.database import get_db
from app.config.config import settings
from app.models.dataset import AnalysisSession, DatasetMetadata
from app.schemas.dataset import AnalysisSessionResponse, DatasetMetadataBase
from app.api.deps import extract_session_token, get_authorized_session
from app.tools.audit import record_audit_event
from app.tools.file_validation import SUPPORTED_TABULAR_EXTENSIONS, validate_dataset_bytes
from app.tools.security import (
    ensure_path_within_roots,
    get_allowed_data_roots,
    safe_internal_error,
    sanitize_dataframe_for_csv,
    sanitize_download_filename,
)

router = APIRouter(
    prefix="/api/datasets",
    tags=["datasets"]
)

ALLOWED_EXTENSIONS = SUPPORTED_TABULAR_EXTENSIONS
_MAX_UPLOAD_BYTES = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024


async def _read_upload_bounded(file: UploadFile) -> bytes:
    """Reads an uploaded file in chunks and aborts immediately if it exceeds MAX_UPLOAD_SIZE_MB."""
    chunks: List[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > _MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _sanitize_filename(raw_name: str) -> str:
    base = os.path.basename((raw_name or "dataset.csv").replace("\\", "/"))
    cleaned = re.sub(r"[\x00-\x1f\x7f<>:\"/\\|?*]+", "_", base).strip()
    return cleaned[:200] or "dataset.csv"


@router.post("/validate")
async def validate_datasets_endpoint(files: List[UploadFile] = File(...)):
    """
    Pre-upload validation endpoint implementing the 8-point File Upload Validation & Warning Checklist
    plus dedicated video/audio media detection without persisting a session.
    """
    if not files:
        raise HTTPException(status_code=400, detail="No files selected for validation.")

    reports = []
    any_blocked = False
    media_warnings = []

    for file in files:
        if not file.filename:
            raise HTTPException(status_code=400, detail="File must have a name.")
        safe_name = _sanitize_filename(file.filename)
        content = await _read_upload_bounded(file)
        report, _ = await asyncio.to_thread(validate_dataset_bytes, content, safe_name, file.content_type)
        reports.append(report)
        if not report["can_proceed"]:
            any_blocked = True
        if report["media_warning"]:
            media_warnings.append(report["media_warning"])

    return {
        "can_proceed": not any_blocked,
        "has_media_files": len(media_warnings) > 0,
        "media_warnings": media_warnings,
        "files": reports,
    }


@router.post("/upload", response_model=AnalysisSessionResponse)
async def upload_datasets(
    request: Request,
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db)
):
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")

    provided_token = extract_session_token(request)
    owner_token = provided_token or (str(uuid.uuid4()) if settings.STRICT_SESSION_AUTH else None)

    # Create a new Analysis Session
    session_id = str(uuid.uuid4())
    db_session = AnalysisSession(id=session_id, owner_token=owner_token, status="created")
    db.add(db_session)

    datasets = []

    for file in files:
        if not file.filename:
            raise HTTPException(status_code=400, detail="File must have a name")

        safe_name = _sanitize_filename(file.filename)
        ext = os.path.splitext(safe_name)[1].lower()
        content = await _read_upload_bounded(file)
        report, parsed_df = await asyncio.to_thread(validate_dataset_bytes, content, safe_name, file.content_type)

        if not report["can_proceed"] or parsed_df is None:
            if report["media_warning"]:
                raise HTTPException(status_code=400, detail=report["media_warning"])
            priority_ids = (
                "supported_format",
                "within_size_limit",
                "safe_content",
                "not_corrupted_or_encrypted",
                "readable_data",
            )
            failed_by_id = {c["id"]: c["message"] for c in report["checklist"] if c["status"] == "fail"}
            for cid in priority_ids:
                if cid in failed_by_id:
                    raise HTTPException(status_code=400, detail=failed_by_id[cid])
            failed = list(failed_by_id.values())
            raise HTTPException(
                status_code=400,
                detail=failed[0] if failed else f"File {file.filename} failed validation.",
            )

        mime_type = file.content_type or mimetypes.guess_type(file.filename)[0] or "text/csv"

        # Normalize all supported formats (CSV, XLSX, XLS, JSON, Parquet, TXT) to UTF-8 CSV on disk
        # so downstream Agents 1-8 execute deterministically without format mismatch.
        internal_filename = f"{uuid.uuid4()}.csv"
        internal_path = os.path.join(settings.UPLOAD_DIR, internal_filename)

        def _persist_csv():
            if ext == ".csv":
                with open(internal_path, "wb") as f:
                    f.write(content)
            else:
                parsed_df.to_csv(internal_path, index=False)

        await asyncio.to_thread(_persist_csv)

        db_dataset = DatasetMetadata(
            id=str(uuid.uuid4()),
            session_id=session_id,
            original_filename=safe_name,
            internal_path=internal_path,
            file_size_bytes=len(content),
            mime_type=mime_type
        )
        db.add(db_dataset)
        datasets.append(db_dataset)

    db.commit()
    db.refresh(db_session)

    record_audit_event(
        db, db_session.id, "ingestion", "dataset_uploaded", "completed",
        details={"files": [ds.original_filename for ds in datasets], "count": len(datasets)},
    )

    return AnalysisSessionResponse(
        session_id=db_session.id,
        status=db_session.status,
        datasets=[
            DatasetMetadataBase.model_validate(ds)
            for ds in datasets
        ],
        session_token=owner_token,
    )

@router.post("/demo/{demo_key}", response_model=AnalysisSessionResponse)
async def load_demo_dataset(demo_key: str, request: Request, db: Session = Depends(get_db)):
    """Creates a new session preloaded with one of the curated demo datasets."""
    demo_files = {
        "churn": ("customer_churn.csv", "sample_data/customer_churn.csv"),
        "sales": ("ecommerce_sales.csv", "sample_data/ecommerce_sales.csv"),
        "health": ("healthcare_diagnostics.csv", "sample_data/healthcare_diagnostics.csv"),
    }
    
    if demo_key not in demo_files:
        raise HTTPException(status_code=404, detail=f"Demo dataset '{demo_key}' not found. Available: {list(demo_files.keys())}")
        
    original_filename, source_rel_path = demo_files[demo_key]
    # Check absolute or relative location
    source_path = os.path.join(os.getcwd(), source_rel_path)
    if not os.path.exists(source_path):
        # Generate on the fly if needed
        script_path = os.path.abspath(os.path.join(os.getcwd(), "create_demo_data.py"))
        if os.path.exists(script_path):
            subprocess.run([sys.executable, script_path], check=False, shell=False, timeout=15)
            
    if not os.path.exists(source_path):
        raise HTTPException(status_code=500, detail="Demo dataset file could not be generated.")

    provided_token = extract_session_token(request)
    owner_token = provided_token or (str(uuid.uuid4()) if settings.STRICT_SESSION_AUTH else None)

    session_id = str(uuid.uuid4())
    db_session = AnalysisSession(id=session_id, owner_token=owner_token, status="created")
    db.add(db_session)
    
    ext = os.path.splitext(original_filename)[1].lower()
    internal_filename = f"{uuid.uuid4()}{ext}"
    internal_path = os.path.join(settings.UPLOAD_DIR, internal_filename)
    
    with open(source_path, "rb") as src, open(internal_path, "wb") as dst:
        content = src.read()
        dst.write(content)
        
    db_dataset = DatasetMetadata(
        id=str(uuid.uuid4()),
        session_id=session_id,
        original_filename=original_filename,
        internal_path=internal_path,
        file_size_bytes=len(content),
        mime_type="text/csv"
    )
    db.add(db_dataset)
    db.commit()
    db.refresh(db_session)
    
    return AnalysisSessionResponse(
        session_id=db_session.id,
        status=db_session.status,
        datasets=[DatasetMetadataBase.model_validate(db_dataset)],
        session_token=owner_token,
    )

@router.get("/sessions")
async def list_recent_sessions(
    request: Request,
    limit: int = 15,
    offset: int = 0,
    q: Optional[str] = None,
    status: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    sort: str = "newest",
    db: Session = Depends(get_db),
):
    """Returns analysis sessions with SQL-level search, status/date filtering, sorting, and pagination."""
    from datetime import datetime as _dt

    safe_limit = max(1, min(int(limit or 15), 50))
    safe_offset = max(0, int(offset or 0))
    provided_token = extract_session_token(request)
    query = db.query(AnalysisSession).options(selectinload(AnalysisSession.datasets))
    if provided_token:
        query = query.filter(AnalysisSession.owner_token == provided_token)
    elif settings.STRICT_SESSION_AUTH:
        return []

    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            AnalysisSession.id.ilike(term)
            | AnalysisSession.datasets.any(DatasetMetadata.original_filename.ilike(term))
        )
    if status and status.strip():
        query = query.filter(AnalysisSession.status == status.strip())
    if date_from and date_from.strip():
        try:
            dt_from = _dt.fromisoformat(date_from.strip())
            query = query.filter(AnalysisSession.created_at >= dt_from)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date_from format. Use ISO-8601 (YYYY-MM-DD).")
    if date_to and date_to.strip():
        try:
            dt_to = _dt.fromisoformat(date_to.strip())
            query = query.filter(AnalysisSession.created_at <= dt_to)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date_to format. Use ISO-8601 (YYYY-MM-DD).")

    order_col = AnalysisSession.created_at.asc() if sort == "oldest" else AnalysisSession.created_at.desc()
    sessions = query.order_by(order_col).offset(safe_offset).limit(safe_limit).all()
    result = []
    for s in sessions:
        ds_names = [d.original_filename for d in s.datasets]
        result.append({
            "session_id": s.id,
            "status": s.status,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "datasets": ds_names,
            "has_combined": bool(s.combined_dataset_path),
            "has_model": bool(s.agent7_state_json),
            "quality_score": s.agent2_quality_score
        })
    return result


class WebCollectRequest(BaseModel):
    topic: str
    max_rows: int = 50
    historical: bool = False


@router.post("/collect-web/plan")
async def plan_web_dataset_endpoint(payload: WebCollectRequest):
    """Pre-search confirmation: returns proposed table name, column headings, or a polite warning."""
    from app.tools.web_collector import preview_web_collection_plan
    return await asyncio.to_thread(preview_web_collection_plan, payload.topic, payload.historical)


@router.post("/collect-web")
async def collect_web_dataset_endpoint(
    payload: WebCollectRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Collects up to 50 real rows from public web tables/APIs and creates an AnalysisSession."""
    from app.tools.web_collector import collect_real_web_dataset

    try:
        collected = await asyncio.to_thread(collect_real_web_dataset, payload.topic, payload.max_rows, payload.historical)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as exc:
        raise safe_internal_error(exc, "Web collection failed")

    df = collected["df"]
    provided_token = extract_session_token(request)
    owner_token = provided_token or (str(uuid.uuid4()) if settings.STRICT_SESSION_AUTH else None)

    session_id = str(uuid.uuid4())
    db_session = AnalysisSession(id=session_id, owner_token=owner_token, status="created")
    db.add(db_session)

    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", payload.topic.strip())[:40].strip("_") or "web_dataset"
    original_filename = f"{slug}.csv"
    internal_path = os.path.join(settings.UPLOAD_DIR, f"{uuid.uuid4()}.csv")
    await asyncio.to_thread(df.to_csv, internal_path, index=False)

    db_dataset = DatasetMetadata(
        id=str(uuid.uuid4()),
        session_id=session_id,
        original_filename=original_filename,
        internal_path=internal_path,
        file_size_bytes=os.path.getsize(internal_path),
        mime_type="text/csv",
    )
    db.add(db_dataset)
    db.commit()

    record_audit_event(
        db, session_id, "ingestion", "web_dataset_collected", "completed",
        details={"topic": payload.topic, "rows": collected["rows"], "sources": collected["source_urls"]},
    )

    return {
        "session_id": session_id,
        "session_token": owner_token,
        "filename": original_filename,
        "rows": collected["rows"],
        "columns": collected["columns"],
        "source_urls": collected["source_urls"],
        "preview": collected["preview"],
        "progress": collected["progress"],
        "quality": collected["quality"],
    }


@router.get("/collect-web/{session_id}/download")
async def download_collected_web_dataset(
    session_id: str,
    format: str = Query("csv"),
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    ds = db.query(DatasetMetadata).filter(DatasetMetadata.session_id == session_id).first()
    if not ds or not os.path.exists(ds.internal_path):
        raise HTTPException(status_code=404, detail="Collected dataset not found.")

    safe_path = ensure_path_within_roots(ds.internal_path, get_allowed_data_roots())

    import pandas as pd
    base = sanitize_download_filename(os.path.splitext(ds.original_filename)[0], "web_dataset")
    df = sanitize_dataframe_for_csv(pd.read_csv(safe_path, low_memory=False))
    if format.lower() == "xlsx":
        buf = io.BytesIO()
        df.to_excel(buf, index=False)
        buf.seek(0)
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{base}.xlsx"'},
        )
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    return StreamingResponse(
        io.BytesIO(csv_bytes),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{base}.csv"'},
    )

