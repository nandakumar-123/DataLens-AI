from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel
import asyncio
import json
import os
import pandas as pd

from app.config.config import settings
from app.database.database import get_db
from app.models.dataset import AnalysisSession, DatasetVersion
from app.api.deps import get_authorized_session
from app.tools.audit import record_audit_event, record_dataset_version, compute_payload_sha256
from app.tools.data_loader import load_dataframe
from app.tools.security import safe_internal_error
from app.tools.profiling import sanitize_for_json
from app.tools.ml_prep import (
    analyze_ml_potential,
    validate_xy,
    check_imbalance,
    detect_leakage,
    recommend_preprocessing,
    suggest_feature_engineering,
    apply_feature_engineering,
)
from app.agents.ml_agent import recommend_learning_type, recommend_features_target

router = APIRouter()


class MLTypeSelection(BaseModel):
    learning_type: str


class MLConfig(BaseModel):
    target: Optional[str] = None
    features: List[str] = []


@router.post("/{session_id}/agent-6/analyze")
async def agent6_analyze(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    if not session.combined_dataset_path:
        raise HTTPException(status_code=400, detail="Session or dataset not found.")

    try:
        session.status = "agent_6_processing"
        db.commit()

        current_path = session.combined_dataset_path
        if session.agent2_state_json:
            a2_state = json.loads(session.agent2_state_json)
            current_path = a2_state.get("current_path", current_path)

        def _run_ml_pot():
            df = load_dataframe(current_path)
            return analyze_ml_potential(df)

        metadata = await asyncio.to_thread(_run_ml_pot)
        rec = await recommend_learning_type(metadata)

        state = {
            "metadata": metadata,
            "ai_learning_type_rec": rec,
            "learning_type": None,
        }
        session.agent6_state_json = json.dumps(state)
        session.status = "agent_6_type_selection"
        db.commit()

        return state
    except Exception as e:
        session.status = "agent_6_error"
        db.commit()
        raise safe_internal_error(e, "ML potential analysis failed")


@router.post("/{session_id}/agent-6/learning-type")
async def agent6_set_learning_type(
    session_id: str,
    payload: MLTypeSelection,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    if not session.agent6_state_json:
        raise HTTPException(status_code=400, detail="Agent 6 state not found.")

    try:
        state = json.loads(session.agent6_state_json)
        learning_type = payload.learning_type

        if learning_type not in ["supervised", "unsupervised"]:
            raise HTTPException(status_code=400, detail="Invalid learning type.")

        state["learning_type"] = learning_type

        if learning_type == "supervised":
            metadata = state.get("metadata", {})
            xy_rec = await recommend_features_target(metadata)
            state["ai_xy_rec"] = xy_rec
            session.status = "agent_6_xy_selection"
        else:
            state["ai_xy_rec"] = None
            session.status = "agent_6_config_review"

        session.agent6_state_json = json.dumps(state)
        db.commit()

        return state
    except HTTPException:
        raise
    except Exception as e:
        raise safe_internal_error(e, "Failed to update learning type")


@router.post("/{session_id}/agent-6/config")
async def agent6_set_config(
    session_id: str,
    payload: MLConfig,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    if not session.agent6_state_json:
        raise HTTPException(status_code=400, detail="Agent 6 state not found.")

    try:
        state = json.loads(session.agent6_state_json)
        learning_type = state.get("learning_type")

        current_path = session.combined_dataset_path
        if session.agent2_state_json:
            a2_state = json.loads(session.agent2_state_json)
            current_path = a2_state.get("current_path", current_path)

        def _prep_config():
            df = load_dataframe(current_path)
            if learning_type == "supervised":
                valid, msg = validate_xy(df, payload.target, payload.features)
                if not valid:
                    return False, msg, {}
                return True, "", {
                    "target": payload.target,
                    "raw_features": list(payload.features),
                    "engineered_features": [],
                    "engineered_operation_ids": [],
                    "features": list(payload.features),
                    "imbalance": check_imbalance(df, payload.target),
                    "leakage": detect_leakage(df, payload.target, payload.features),
                    "preprocessing": recommend_preprocessing(df, payload.features),
                    "feature_engineering_suggestions": suggest_feature_engineering(df, payload.features, payload.target),
                }
            all_cols = list(df.columns)
            return True, "", {
                "target": None,
                "raw_features": all_cols,
                "engineered_features": [],
                "engineered_operation_ids": [],
                "features": all_cols,
                "imbalance": {"detected": False, "reason": "Not applicable for unsupervised"},
                "leakage": [],
                "preprocessing": recommend_preprocessing(df, all_cols),
            }

        ok, err_msg, cfg_updates = await asyncio.to_thread(_prep_config)
        if not ok:
            raise HTTPException(status_code=400, detail=err_msg)
        state.update(cfg_updates)

        session.status = "agent_6_completed"
        session.agent6_state_json = json.dumps(sanitize_for_json(state))
        db.commit()

        record_audit_event(
            db, session_id, "agent-6", "ml_config_approved", "completed",
            details={
                "learning_type": learning_type,
                "target": state.get("target"),
                "features_count": len(state.get("features", [])),
                "leakage_warnings": len(state.get("leakage", [])),
            },
        )

        return sanitize_for_json(state)
    except HTTPException:
        raise
    except Exception as e:
        raise safe_internal_error(e, "Failed to save ML configuration")


@router.get("/{session_id}/agent-6/result")
async def agent6_result(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):
    if not session.agent6_state_json:
        raise HTTPException(status_code=404, detail="Agent 6 state not found.")

    return sanitize_for_json(json.loads(session.agent6_state_json))


class FeatureEngineeringRequest(BaseModel):
    operation_ids: List[str] = []


@router.post("/{session_id}/agent-6/engineer")
async def agent6_apply_feature_engineering(
    session_id: str,
    payload: FeatureEngineeringRequest,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    if not session.agent6_state_json:
        raise HTTPException(status_code=400, detail="Agent 6 state not found.")
    state = json.loads(session.agent6_state_json)
    a2_state = json.loads(session.agent2_state_json) if session.agent2_state_json else {}
    current_path = a2_state.get("current_path", session.combined_dataset_path)
    if not current_path or not os.path.exists(current_path):
        raise HTTPException(status_code=404, detail="Active dataset file not found.")

    sorted_ops = sorted(set(payload.operation_ids))
    op_sig = f"agent6_feature_engineering:{','.join(sorted_ops)}"
    op_digest = compute_payload_sha256(sorted_ops)[:8]

    existing_engineered = list(state.get("engineered_features", []))
    raw_features = list(
        state.get("raw_features")
        or [c for c in state.get("features", []) if c not in set(existing_engineered)]
    )

    # Avoid duplicate DatasetVersion records if retrying exact same operation on current dataset
    latest_ver = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.session_id == session_id)
        .order_by(DatasetVersion.version_number.desc())
        .first()
    )
    if latest_ver and latest_ver.operation == op_sig and latest_ver.file_path == current_path:
        return sanitize_for_json({
            "added_columns": [],
            "raw_features": raw_features,
            "engineered_features": existing_engineered,
            "features": raw_features + [c for c in existing_engineered if c not in raw_features],
            "dataset_version": latest_ver.version_number,
            "file_hash": latest_ver.sha256_hash if hasattr(latest_ver, "sha256_hash") else latest_ver.file_hash,
            "dataset_path": current_path,
        })

    next_v = (latest_ver.version_number + 1) if latest_ver else 1
    out_dir = settings.UPLOAD_DIR if os.path.isdir(settings.UPLOAD_DIR) else os.path.dirname(current_path)
    os.makedirs(out_dir, exist_ok=True)
    new_path = os.path.join(out_dir, f"engineered_{session_id[:8]}_v{next_v}_{op_digest}.csv")

    def _run():
        df = load_dataframe(current_path)
        updated_df, added_cols = apply_feature_engineering(df, sorted_ops)
        updated_df.to_csv(new_path, index=False)
        return added_cols

    added_cols = await asyncio.to_thread(_run)

    # Record versioned snapshot and SHA-256 before updating active current_path
    ver_obj = record_dataset_version(db, session_id, new_path, op_sig)

    for c in added_cols:
        if c not in existing_engineered:
            existing_engineered.append(c)

    all_ops = sorted(set(state.get("engineered_operation_ids", [])) | set(sorted_ops))
    state["raw_features"] = raw_features
    state["engineered_features"] = existing_engineered
    state["engineered_operation_ids"] = all_ops
    state["features"] = raw_features + [c for c in existing_engineered if c not in raw_features]
    state["current_dataset_path"] = new_path

    a2_state["current_path"] = new_path
    session.agent2_state_json = json.dumps(sanitize_for_json(a2_state))
    session.agent6_state_json = json.dumps(sanitize_for_json(state))
    db.commit()

    record_audit_event(
        db, session_id, "agent-6", "feature_engineering_applied", "completed",
        details={
            "added_columns": added_cols,
            "dataset_version": ver_obj.version_number,
            "file_path": new_path,
            "file_hash": ver_obj.file_hash,
        },
        file_path=new_path,
    )
    return sanitize_for_json({
        "added_columns": added_cols,
        "raw_features": raw_features,
        "engineered_features": existing_engineered,
        "features": state["features"],
        "dataset_version": ver_obj.version_number,
        "file_hash": ver_obj.file_hash,
        "dataset_path": new_path,
    })
