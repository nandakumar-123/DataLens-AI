from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
import asyncio
import os
import json
import pandas as pd

from app.database.database import get_db
from app.models.dataset import AnalysisSession
from app.api.deps import get_authorized_session
from app.tools.profiling import sanitize_for_json
from app.tools.data_loader import load_dataframe
from app.tools.security import ensure_path_within_roots, get_allowed_data_roots, safe_internal_error

router = APIRouter()


@router.get("/{session_id}/agent-3/validate")
async def validate_dataset(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):

    current_path = session.combined_dataset_path
    if session.agent2_state_json:
        state = json.loads(session.agent2_state_json)
        current_path = state.get("current_path", current_path)

    if not current_path or not os.path.exists(current_path):
        raise HTTPException(status_code=400, detail="Cleaned combined dataset not found")

    try:
        session.status = "agent_3_processing"
        db.commit()

        def _validate_sync():
            df = load_dataframe(current_path)
            if df.empty or len(df.columns) == 0:
                raise ValueError("Dataset is empty or has no columns.")

            numeric_cols = df.select_dtypes(include="number").columns.tolist()
            date_cols = df.select_dtypes(include="datetime").columns.tolist()
            categorical_cols = [c for c in df.columns if c not in numeric_cols and c not in date_cols]
            missing_count = int(df.isna().sum().sum())
            preview = df.head(5).to_dict(orient="records")
            return sanitize_for_json({
                "status": "validated",
                "filename": "Cleaned Combined Dataset",
                "rows": len(df),
                "columns": len(df.columns),
                "numeric_columns": len(numeric_cols),
                "categorical_columns": len(categorical_cols),
                "date_columns": len(date_cols),
                "missing_values": missing_count,
                "preview": preview,
            })

        payload = await asyncio.to_thread(_validate_sync)
        session.status = "agent_3_completed"
        db.commit()
        return payload
    except Exception as e:
        session.status = "agent_3_error"
        db.commit()
        raise safe_internal_error(e, "Dataset validation failed")


@router.get("/{session_id}/agent-3/download")
async def download_agent3_dataset(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):

    current_path = session.combined_dataset_path
    if session.agent2_state_json:
        state = json.loads(session.agent2_state_json)
        current_path = state.get("current_path", current_path)

    if not current_path or not os.path.exists(current_path):
        raise HTTPException(status_code=404, detail="Dataset not found")

    safe_path = ensure_path_within_roots(current_path, get_allowed_data_roots())
    return FileResponse(
        path=safe_path,
        filename=f"datalens_ready_{session_id}.csv",
        media_type="text/csv",
    )
