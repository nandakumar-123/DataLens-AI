from typing import Optional
from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel
import asyncio
import os
import json
import pandas as pd

from app.database.database import get_db
from app.models.dataset import AnalysisSession
from app.api.deps import get_authorized_session
from app.tools.profiling import sanitize_for_json
from app.tools.audit import record_audit_event, verify_llm_numbers
from app.tools.data_loader import load_dataframe
from app.tools.security import safe_internal_error
from app.tools.discovery import discover_anomalies_and_patterns
from app.tools.forecasting import compute_interactive_explore, compute_timeseries_forecast
from app.tools.statistics import (
    calculate_descriptive_stats,
    calculate_categorical_stats,
    calculate_correlations,
    run_hypothesis_tests,
)
from app.agents.research_agent import generate_statistical_summary, answer_statistical_question

router = APIRouter()


class AskRequest(BaseModel):
    question: str


class ForecastRequest(BaseModel):
    date_column: Optional[str] = None
    metric_column: Optional[str] = None
    horizon: int = 12


@router.post("/{session_id}/agent-4/analyze")
async def run_agent_4_analysis(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):

    current_path = session.combined_dataset_path
    if session.agent2_state_json:
        state = json.loads(session.agent2_state_json)
        current_path = state.get("current_path", current_path)

    if not current_path or not os.path.exists(current_path):
        raise HTTPException(status_code=400, detail="Cleaned dataset not found. Complete previous agents first.")

    try:
        session.status = "agent_4_processing"
        db.commit()

        def _compute_stats():
            df = load_dataframe(current_path)
            numeric_cols = df.select_dtypes(include="number").columns.tolist()
            date_cols = df.select_dtypes(include="datetime").columns.tolist()
            categorical_cols = [c for c in df.columns if c not in numeric_cols and c not in date_cols]
            return {
                "rows": len(df),
                "columns": len(df.columns),
                "numerical_count": len(numeric_cols),
                "categorical_count": len(categorical_cols),
                "descriptive": calculate_descriptive_stats(df, numeric_cols),
                "categorical": calculate_categorical_stats(df, categorical_cols),
                "correlations": calculate_correlations(df, numeric_cols),
                "hypothesis_tests": run_hypothesis_tests(df, numeric_cols, categorical_cols),
                "discovery": discover_anomalies_and_patterns(df),
            }

        stats_payload = await asyncio.to_thread(_compute_stats)

        ai_summary = await generate_statistical_summary(stats_payload)
        stats_payload["ai_summary"] = ai_summary
        stats_payload["ai_verification"] = verify_llm_numbers(ai_summary, stats_payload)

        sanitized = sanitize_for_json(stats_payload)
        session.agent4_state_json = json.dumps(sanitized)
        session.status = "agent_4_completed"
        db.commit()
        record_audit_event(
            db, session_id, "agent-4", "statistical_and_pattern_discovery", "completed",
            details={
                "rows": stats_payload["rows"],
                "anomalies_flagged": stats_payload["discovery"]["multivariate_anomalies"]["total_flagged"],
                "pattern_rules": len(stats_payload["discovery"]["pattern_rules"]),
                "ai_verified": stats_payload["ai_verification"]["verified"],
            },
        )
        return sanitized
    except Exception as e:
        session.status = "agent_4_error"
        db.commit()
        raise safe_internal_error(e, "Statistical analysis failed")


@router.post("/{session_id}/agent-4/ask")
async def ask_agent_4_question(
    session_id: str,
    req: AskRequest,
    session: AnalysisSession = Depends(get_authorized_session),
):
    if not session.agent4_state_json:
        raise HTTPException(status_code=400, detail="Agent 4 analysis not found. Run analysis first.")
    stats = json.loads(session.agent4_state_json)
    try:
        answer = await answer_statistical_question(req.question, stats)
        verification = verify_llm_numbers(answer, stats)
        return {"answer": answer, "verification": verification}
    except Exception as e:
        raise safe_internal_error(e, "Statistical Q&A failed")


@router.get("/{session_id}/agent-5/explore")
async def agent5_explore(
    session_id: str,
    filter_col: Optional[str] = Query(None),
    filter_val: Optional[str] = Query(None),
    session: AnalysisSession = Depends(get_authorized_session),
):
    current_path = session.combined_dataset_path
    if session.agent2_state_json:
        state = json.loads(session.agent2_state_json)
        current_path = state.get("current_path", current_path)
    if not current_path or not os.path.exists(current_path):
        raise HTTPException(status_code=400, detail="Dataset not found.")

    def _run():
        df = load_dataframe(current_path)
        return sanitize_for_json(compute_interactive_explore(df, filter_col=filter_col, filter_val=filter_val))

    return await asyncio.to_thread(_run)


@router.post("/{session_id}/agent-5/forecast")
async def agent5_forecast(
    session_id: str,
    req: ForecastRequest,
    session: AnalysisSession = Depends(get_authorized_session),
):
    current_path = session.combined_dataset_path
    if session.agent2_state_json:
        state = json.loads(session.agent2_state_json)
        current_path = state.get("current_path", current_path)
    if not current_path or not os.path.exists(current_path):
        raise HTTPException(status_code=400, detail="Dataset not found.")

    def _run():
        df = load_dataframe(current_path)
        return sanitize_for_json(
            compute_timeseries_forecast(df, date_col=req.date_column, metric_col=req.metric_column, horizon=req.horizon)
        )

    try:
        return await asyncio.to_thread(_run)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
