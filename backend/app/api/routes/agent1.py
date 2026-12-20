from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from typing import List
from pydantic import BaseModel
import asyncio
import os
import json
import pandas as pd
import polars as pl

from app.database.database import get_db
from app.models.dataset import AnalysisSession, DatasetMetadata
from app.api.deps import get_authorized_session
from app.tools.profiling import profile_dataset, sanitize_for_json
from app.tools.audit import record_audit_event, record_dataset_version
from app.tools.relationship_analysis import analyze_relationships
from app.tools.combination import execute_join, execute_concatenate
from app.tools.security import ensure_path_within_roots, get_allowed_data_roots, safe_internal_error
from app.agents.ingestion_agent import recommend_relationship
from app.agents.combination_agent import generate_combination_plan
from app.config.config import settings

router = APIRouter()


class CombinePlanRequest(BaseModel):
    prompt: str


class CombineRequest(BaseModel):
    combination_type: str = "JOIN"  # JOIN or CONCATENATE
    left: str = None
    right: str = None
    left_key: str = None
    right_key: str = None
    type: str = "LEFT"
    datasets: List[str] = []


@router.post("/{session_id}/agent-1/profile")
async def run_agent_1_profile(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):

    datasets = db.query(DatasetMetadata).filter(DatasetMetadata.session_id == session_id).all()
    if not datasets:
        raise HTTPException(status_code=400, detail="No datasets uploaded for this session")

    try:
        session.status = "agent_1_processing"
        db.commit()

        def _profile_all():
            out_profiles = []
            for ds in datasets:
                if not os.path.exists(ds.internal_path):
                    raise FileNotFoundError(f"File missing for {ds.original_filename}")
                out_profiles.append(profile_dataset(ds.internal_path, ds.original_filename))
            return out_profiles

        try:
            profiles = await asyncio.to_thread(_profile_all)
        except FileNotFoundError as fnf:
            raise safe_internal_error(fnf, "Source dataset file missing")

        if len(datasets) == 1:
            session.combined_dataset_path = datasets[0].internal_path
            session.status = "agent_1_completed"
            session.agent2_state_json = None
            session.agent2_attempts = 0
            session.agent2_quality_score = None
            db.commit()
            record_dataset_version(db, session_id, datasets[0].internal_path, "initial_single_dataset")
            record_audit_event(
                db, session_id, "agent-1", "single_dataset_bypass", "completed",
                details={"filename": datasets[0].original_filename},
                file_path=datasets[0].internal_path,
            )
            return sanitize_for_json({
                "session_id": session_id,
                "status": "completed",
                "profiles": profiles,
                "relationships": [],
                "recommendation": None,
            })

        dataset_map = {ds.original_filename: ds.internal_path for ds in datasets}
        relationships = await asyncio.to_thread(analyze_relationships, profiles, dataset_map)
        ai_recommendation = await recommend_relationship(profiles, relationships)

        session.status = "agent_1_profiled"
        db.commit()

        sanitized = sanitize_for_json({
            "session_id": session_id,
            "status": "profiled",
            "profiles": profiles,
            "relationships": relationships,
            "recommendation": ai_recommendation,
        })

        try:
            json.dumps(sanitized, allow_nan=False)
        except ValueError:
            raise RuntimeError(f"JSON NaN serialization error. Data: {repr(sanitized)}")

        return sanitized

    except HTTPException:
        raise
    except Exception as e:
        session.status = "agent_1_error"
        db.commit()
        raise safe_internal_error(e, "Agent 1 processing failed")


@router.post("/{session_id}/agent-1/combination-plan")
async def get_combination_plan(
    session_id: str,
    req: CombinePlanRequest,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):

    datasets = db.query(DatasetMetadata).filter(DatasetMetadata.session_id == session_id).all()
    profiles = []
    for ds in datasets:
        if os.path.exists(ds.internal_path):
            profiles.append(profile_dataset(ds.internal_path, ds.original_filename))

    result = await generate_combination_plan(req.prompt, profiles)
    if result.get("error"):
        raise HTTPException(status_code=400, detail=result["error"])

    return result["combination_plan"]


@router.post("/{session_id}/agent-1/combine")
async def combine_datasets(
    session_id: str,
    req: CombineRequest,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):

    datasets = db.query(DatasetMetadata).filter(DatasetMetadata.session_id == session_id).all()
    dataset_map = {ds.original_filename: ds.internal_path for ds in datasets}

    if session.combined_dataset_path:
        dataset_map["__previous_combined__"] = session.combined_dataset_path
        if req.left not in dataset_map and (req.left == "Combined Dataset" or req.left == "CURRENT_RESULT"):
            req.left = "__previous_combined__"

    try:
        if req.combination_type == "CONCATENATE":
            plan = {"datasets": req.datasets}
            if session.combined_dataset_path:
                dataset_map["__previous_combined__"] = session.combined_dataset_path
                plan["datasets"] = [
                    "__previous_combined__" if d in ["Combined Dataset", "CURRENT_RESULT"] else d
                    for d in plan["datasets"]
                ]
            result = await asyncio.to_thread(execute_concatenate, plan, dataset_map, settings.UPLOAD_DIR)
        else:
            plan = {
                "left": req.left,
                "right": req.right,
                "left_key": req.left_key,
                "right_key": req.right_key,
                "type": req.type,
            }
            result = await asyncio.to_thread(execute_join, plan, dataset_map, settings.UPLOAD_DIR)

        session.combined_dataset_path = result["result_path"]
        session.status = "agent_1_completed"
        session.agent2_state_json = None
        session.agent2_attempts = 0
        session.agent2_quality_score = None
        db.commit()

        record_dataset_version(db, session_id, result["result_path"], f"combine_{req.combination_type.lower()}")
        record_audit_event(
            db, session_id, "agent-1", "combine_approved", "completed",
            details={"combination_type": req.combination_type, "rows": result.get("rows"), "columns": result.get("columns")},
            file_path=result["result_path"],
        )

        return result
    except ValueError as ve:
        session.status = "agent_1_combination_error"
        db.commit()
        raise HTTPException(
            status_code=400,
            detail={
                "error_code": "COMBINATION_VALIDATION_ERROR",
                "title": "Combination Error",
                "message": str(ve),
                "recoverable": True,
            },
        )
    except Exception:
        session.status = "agent_1_error"
        db.commit()
        raise HTTPException(
            status_code=500,
            detail={
                "error_code": "INTERNAL_PROCESSING_ERROR",
                "title": "Combination Could Not Be Completed",
                "message": "The dataset combination requires more processing resources than currently available or an unexpected error occurred.",
                "recoverable": False,
            },
        )


@router.get("/{session_id}/agent-1/result")
async def get_agent_1_result(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):

    datasets = db.query(DatasetMetadata).filter(DatasetMetadata.session_id == session_id).all()

    target_path = session.combined_dataset_path or (datasets[0].internal_path if datasets else None)
    if target_path and os.path.exists(target_path):
        def _count_shape():
            try:
                lf = pl.scan_csv(target_path)
                cols_cnt = len(lf.collect_schema().names())
                rows_cnt = lf.select(pl.len()).collect().item() if cols_cnt > 0 else 0
                return rows_cnt, cols_cnt
            except Exception:
                header_df = pd.read_csv(target_path, nrows=0)
                c_cnt = len(header_df.columns)
                r_cnt = sum(len(chunk) for chunk in pd.read_csv(target_path, usecols=[0], chunksize=50000)) if c_cnt > 0 else 0
                return r_cnt, c_cnt

        row_count, col_count = await asyncio.to_thread(_count_shape)
        return {
            "status": session.status,
            "datasets_combined": len(datasets) if session.combined_dataset_path else 1,
            "filename": f"datalens_combined_{session_id}.csv" if (len(datasets) > 1 and session.combined_dataset_path) else datasets[0].original_filename,
            "rows": row_count,
            "columns": col_count,
        }

    raise HTTPException(status_code=400, detail="Combination not yet complete")


@router.get("/{session_id}/agent-1/download")
async def download_combined(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):

    if not session.combined_dataset_path or not os.path.exists(session.combined_dataset_path):
        raise HTTPException(status_code=404, detail="Combined dataset not found")

    safe_path = ensure_path_within_roots(session.combined_dataset_path, get_allowed_data_roots())
    return FileResponse(
        path=safe_path,
        filename=f"datalens_combined_{session_id}.csv",
        media_type="text/csv",
    )
