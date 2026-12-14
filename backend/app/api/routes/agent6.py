from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel
import asyncio
import json
import pandas as pd

from app.database.database import get_db
from app.models.dataset import AnalysisSession
from app.api.deps import get_authorized_session
from app.tools.audit import record_audit_event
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
            df = pd.read_csv(current_path, low_memory=False)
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
        raise HTTPException(status_code=500, detail=str(e))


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
        raise HTTPException(status_code=500, detail=str(e))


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
            df = pd.read_csv(current_path, low_memory=False)
            if learning_type == "supervised":
                valid, msg = validate_xy(df, payload.target, payload.features)
                if not valid:
                    return False, msg, {}
                return True, "", {
                    "target": payload.target,
                    "features": payload.features,
                    "imbalance": check_imbalance(df, payload.target),
                    "leakage": detect_leakage(df, payload.target, payload.features),
                    "preprocessing": recommend_preprocessing(df, payload.features),
                    "feature_engineering_suggestions": suggest_feature_engineering(df, payload.features, payload.target),
                }
            return True, "", {
                "target": None,
                "features": list(df.columns),
                "imbalance": {"detected": False, "reason": "Not applicable for unsupervised"},
                "leakage": [],
                "preprocessing": recommend_preprocessing(df, list(df.columns)),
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
        raise HTTPException(status_code=500, detail=str(e))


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
    current_path = session.combined_dataset_path
    if session.agent2_state_json:
        a2_state = json.loads(session.agent2_state_json)
        current_path = a2_state.get("current_path", current_path)

    def _run():
        df = pd.read_csv(current_path, low_memory=False)
        updated_df, added_cols = apply_feature_engineering(df, payload.operation_ids)
        updated_df.to_csv(current_path, index=False)
        return added_cols

    added_cols = await asyncio.to_thread(_run)
    existing_feats = state.get("features", [])
    for c in added_cols:
        if c not in existing_feats:
            existing_feats.append(c)
    state["features"] = existing_feats
    state["engineered_features"] = added_cols
    session.agent6_state_json = json.dumps(sanitize_for_json(state))
    db.commit()

    record_audit_event(
        db, session_id, "agent-6", "feature_engineering_applied", "completed",
        details={"added_columns": added_cols},
    )
    return sanitize_for_json({"added_columns": added_cols, "features": existing_feats})
