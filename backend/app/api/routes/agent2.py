from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from typing import Dict
from pydantic import BaseModel
import asyncio
import os
import json
import uuid
import pandas as pd

from app.database.database import get_db
from app.models.dataset import AnalysisSession, DatasetMetadata, DatasetVersion, AuditLog
from app.api.deps import get_authorized_session
from app.tools.profiling import sanitize_for_json
from app.tools.quality import analyze_quality, apply_cleaning, preview_cleaning
from app.tools.audit import record_audit_event, record_dataset_version
from app.tools.data_loader import load_dataframe
from app.tools.security import safe_internal_error
from app.agents.cleaning_agent import recommend_cleaning
from app.config.config import settings

router = APIRouter()


class CleanDecisions(BaseModel):
    duplicates: str = "keep"
    missing: Dict[str, str] = {}
    outliers: Dict[str, str] = {}
    normalize_text: Dict[str, str] = {}
    coerce_types: Dict[str, str] = {}


@router.post("/{session_id}/agent-2/analyze")
async def analyze_quality_endpoint(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):

    if not session.combined_dataset_path or not os.path.exists(session.combined_dataset_path):
        raise HTTPException(status_code=400, detail="Combined dataset missing. Complete Agent 1 first.")

    try:
        session.status = "agent_2_processing"
        db.commit()

        state = json.loads(session.agent2_state_json) if session.agent2_state_json else {}
        current_path = state.get("current_path", session.combined_dataset_path)

        df = await asyncio.to_thread(load_dataframe, current_path)
        quality_report = await asyncio.to_thread(analyze_quality, df)
        recommendations = await recommend_cleaning(quality_report)

        state["initial_report"] = quality_report
        state["current_report"] = quality_report
        state["recommendations"] = recommendations
        state["current_path"] = current_path

        session.agent2_quality_score = quality_report["score"]
        session.agent2_state_json = json.dumps(sanitize_for_json(state))

        if quality_report["score"] >= 95.0 or session.agent2_attempts >= 3:
            session.status = "agent_2_completed"
        else:
            session.status = "agent_2_approval_needed"

        db.commit()

        return sanitize_for_json({
            "score": quality_report["score"],
            "attempts": session.agent2_attempts,
            "report": quality_report,
            "recommendations": recommendations,
        })
    except Exception as e:
        session.status = "agent_2_error"
        db.commit()
        raise safe_internal_error(e, "Data quality analysis failed")


@router.post("/{session_id}/agent-2/preview-clean")
async def preview_cleaning_endpoint(
    session_id: str,
    decisions: CleanDecisions,
    session: AnalysisSession = Depends(get_authorized_session),
):
    if not session.combined_dataset_path or not os.path.exists(session.combined_dataset_path):
        raise HTTPException(status_code=400, detail="Combined dataset missing. Complete Agent 1 first.")
    state = json.loads(session.agent2_state_json) if session.agent2_state_json else {}
    current_path = state.get("current_path", session.combined_dataset_path)
    cleaning_dict = decisions.model_dump() if hasattr(decisions, "model_dump") else decisions.dict()

    def _run_preview():
        df = load_dataframe(current_path)
        return sanitize_for_json(preview_cleaning(df, cleaning_dict))

    return await asyncio.to_thread(_run_preview)


@router.post("/{session_id}/agent-2/clean")
async def apply_cleaning_endpoint(
    session_id: str,
    decisions: CleanDecisions,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):

    if session.agent2_attempts >= 3:
        raise HTTPException(status_code=400, detail="Maximum safe cleaning attempts reached (3/3).")

    try:
        state = json.loads(session.agent2_state_json)
        current_path = state.get("current_path", session.combined_dataset_path)

        cleaning_dict = decisions.model_dump() if hasattr(decisions, "model_dump") else decisions.dict()
        new_path = os.path.join(settings.UPLOAD_DIR, f"cleaned_{uuid.uuid4().hex}.csv")

        def _do_clean():
            df = load_dataframe(current_path)
            cleaned_df = apply_cleaning(df, cleaning_dict)
            cleaned_df.to_csv(new_path, index=False)
            return analyze_quality(cleaned_df)

        new_report = await asyncio.to_thread(_do_clean)

        history = state.get("history", [])
        history.append({
            "attempt": session.agent2_attempts + 1,
            "old_score": session.agent2_quality_score,
            "new_score": new_report["score"],
        })

        state["history"] = history
        state["current_report"] = new_report
        state["current_path"] = new_path

        session.agent2_attempts += 1
        session.agent2_quality_score = new_report["score"]
        session.agent2_state_json = json.dumps(sanitize_for_json(state))

        if new_report["score"] >= 95.0 or session.agent2_attempts >= 3:
            session.status = "agent_2_completed"
        else:
            session.status = "agent_2_approval_needed"

        db.commit()

        # Record initial baseline version if none exists yet
        if session.agent2_attempts == 1 and current_path:
            existing_v = db.query(DatasetVersion).filter(DatasetVersion.session_id == session_id).count()
            if existing_v == 0:
                record_dataset_version(db, session_id, current_path, "pre_cleaning_baseline", quality_score=history[-1]["old_score"])

        record_dataset_version(db, session_id, new_path, f"cleaning_attempt_{session.agent2_attempts}", quality_score=new_report["score"])
        record_audit_event(
            db, session_id, "agent-2", "clean_approved", "completed",
            details={"attempt": session.agent2_attempts, "old_score": history[-1]["old_score"], "new_score": new_report["score"], "decisions": cleaning_dict},
            file_path=new_path,
        )

        return sanitize_for_json({
            "status": session.status,
            "score": new_report["score"],
            "attempts": session.agent2_attempts,
            "report": new_report,
            "history": history,
        })
    except Exception as e:
        raise safe_internal_error(e, "Data cleaning failed")


@router.get("/{session_id}/agent-2/result")
async def get_cleaning_result(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):
    if not session.agent2_state_json:
        raise HTTPException(status_code=404, detail="Agent 2 state not found")

    state = json.loads(session.agent2_state_json)

    return sanitize_for_json({
        "status": session.status,
        "score": session.agent2_quality_score,
        "attempts": session.agent2_attempts,
        "initial_report": state.get("initial_report"),
        "current_report": state.get("current_report"),
        "history": state.get("history", []),
        "ai_summary": state.get("recommendations", {}).get("ai_summary", "No AI summary generated."),
    })


@router.get("/{session_id}/agent-2/versions")
async def list_dataset_versions(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    versions = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.session_id == session_id)
        .order_by(DatasetVersion.version_number.asc())
        .all()
    )
    return [
        {
            "version_number": v.version_number,
            "operation": v.operation,
            "quality_score": v.quality_score,
            "file_hash": v.file_hash,
            "created_at": v.created_at.isoformat() if v.created_at else None,
        }
        for v in versions
    ]


@router.post("/{session_id}/agent-2/undo")
async def undo_last_cleaning(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    versions = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.session_id == session_id)
        .order_by(DatasetVersion.version_number.desc())
        .all()
    )
    if len(versions) < 2:
        raise HTTPException(status_code=400, detail="No previous dataset version available to undo.")

    latest = versions[0]
    previous = versions[1]
    if not os.path.exists(previous.file_path):
        raise HTTPException(status_code=404, detail="Previous dataset version file not found.")

    state = json.loads(session.agent2_state_json) if session.agent2_state_json else {}
    df_prev = load_dataframe(previous.file_path)
    prev_report = analyze_quality(df_prev)

    state["current_path"] = previous.file_path
    state["current_report"] = prev_report
    session.agent2_attempts = max(0, (session.agent2_attempts or 0) - 1)
    session.agent2_quality_score = prev_report["score"]
    session.status = "agent_2_approval_needed"
    session.agent2_state_json = json.dumps(sanitize_for_json(state))

    db.delete(latest)
    db.commit()

    record_audit_event(
        db, session_id, "agent-2", "undo_cleaning", "completed",
        details={"restored_version": previous.version_number, "score": prev_report["score"]},
        file_path=previous.file_path,
    )

    return sanitize_for_json({
        "status": session.status,
        "restored_version": previous.version_number,
        "score": prev_report["score"],
        "attempts": session.agent2_attempts,
    })


@router.get("/{session_id}/audit-logs")
async def get_session_audit_logs(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.session_id == session_id)
        .order_by(AuditLog.created_at.asc())
        .all()
    )
    return [
        {
            "id": log.id,
            "agent_name": log.agent_name,
            "action": log.action,
            "status": log.status,
            "result_hash": log.result_hash,
            "details": json.loads(log.details_json) if log.details_json else None,
            "created_at": log.created_at.isoformat() if log.created_at else None,
        }
        for log in logs
    ]


@router.get("/{session_id}/lineage")
async def get_session_lineage(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    """Returns full end-to-end data lineage, version hashes, model bindings, and audit trail."""
    sources = db.query(DatasetMetadata).filter(DatasetMetadata.session_id == session_id).all()
    versions = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.session_id == session_id)
        .order_by(DatasetVersion.version_number.asc())
        .all()
    )
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.session_id == session_id)
        .order_by(AuditLog.created_at.asc())
        .all()
    )

    a6_state = json.loads(session.agent6_state_json) if session.agent6_state_json else {}
    a7_state = json.loads(session.agent7_state_json) if session.agent7_state_json else {}
    best_model = a7_state.get("best_model")

    return sanitize_for_json({
        "session_id": session_id,
        "status": session.status,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "can_undo_cleaning": len(versions) >= 2 and (session.agent2_attempts or 0) > 0,
        "sources": [
            {
                "id": s.id,
                "filename": s.original_filename,
                "file_size_bytes": s.file_size_bytes,
                "mime_type": s.mime_type,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in sources
        ],
        "versions": [
            {
                "version_number": v.version_number,
                "operation": v.operation,
                "quality_score": v.quality_score,
                "file_hash": v.file_hash,
                "created_at": v.created_at.isoformat() if v.created_at else None,
            }
            for v in versions
        ],
        "ml_lineage": {
            "learning_type": a6_state.get("learning_type"),
            "problem_type": a7_state.get("problem_type"),
            "target": a6_state.get("target"),
            "features": a6_state.get("features", []),
            "best_model": best_model.get("name") if best_model else None,
            "best_model_id": best_model.get("model_id") if best_model else None,
            "best_cv_score": best_model.get("cv_score") if best_model else None,
            "retrain_triggered": a7_state.get("retrain_triggered", False),
        },
        "audit_trail": [
            {
                "id": log.id,
                "agent_name": log.agent_name,
                "action": log.action,
                "status": log.status,
                "result_hash": log.result_hash,
                "details": json.loads(log.details_json) if log.details_json else None,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in logs
        ],
    })


@router.get("/{session_id}/lineage/recipe")
async def export_reproducible_recipe(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    """Generates a deterministic JSON & executable Python transformation recipe for reproducibility."""
    sources = db.query(DatasetMetadata).filter(DatasetMetadata.session_id == session_id).all()
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.session_id == session_id)
        .order_by(AuditLog.created_at.asc())
        .all()
    )

    cleaning_steps = []
    combine_steps = []
    for log in logs:
        details = json.loads(log.details_json) if log.details_json else {}
        if log.agent_name == "agent-1" and log.action == "combine_approved":
            combine_steps.append(details)
        elif log.agent_name == "agent-2" and log.action == "clean_approved":
            cleaning_steps.append(details.get("decisions", {}))

    a6_state = json.loads(session.agent6_state_json) if session.agent6_state_json else {}
    a7_state = json.loads(session.agent7_state_json) if session.agent7_state_json else {}

    recipe = {
        "session_id": session_id,
        "source_files": [s.original_filename for s in sources],
        "combine_steps": combine_steps,
        "cleaning_steps": cleaning_steps,
        "ml_config": {
            "learning_type": a6_state.get("learning_type"),
            "target": a6_state.get("target"),
            "features": a6_state.get("features", []),
            "best_model": (a7_state.get("best_model") or {}).get("name"),
        },
    }

    py_lines = [
        "# Reproducible DataLens AI Transformation Recipe",
        f"# Session: {session_id}",
        "import json",
        "import pandas as pd",
        "from app.tools.quality import apply_cleaning",
        "",
        f"RECIPE = {json.dumps(recipe, indent=2)}",
        "",
        "def replay_cleaning(df: pd.DataFrame) -> pd.DataFrame:",
        "    out = df.copy()",
        "    for step in RECIPE['cleaning_steps']:",
        "        out = apply_cleaning(out, step)",
        "    return out",
    ]

    return sanitize_for_json({
        "recipe_json": recipe,
        "python_script": "\n".join(py_lines),
    })


class SlaRulesRequest(BaseModel):
    min_rows: int = 10
    max_missing_pct: float = 5.0
    max_duplicate_pct: float = 5.0
    non_negative_columns: list[str] = []


@router.post("/{session_id}/agent-2/sla-check")
async def agent2_sla_check(
    session_id: str,
    payload: SlaRulesRequest,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    """Evaluates user-defined Data Quality SLA pass/fail rules on the active dataset."""
    state = json.loads(session.agent2_state_json) if session.agent2_state_json else {}
    current_path = state.get("current_path", session.combined_dataset_path)
    if not current_path or not os.path.exists(current_path):
        raise HTTPException(status_code=404, detail="Dataset file not found.")

    def _check():
        df = load_dataframe(current_path)
        rules = []
        n_rows = int(len(df))
        n_cells = int(df.size) if df.size else 1
        missing_pct = round((float(df.isna().sum().sum()) / n_cells) * 100.0, 2) if n_rows > 0 else 100.0
        dup_pct = round((float(df.duplicated().sum()) / max(n_rows, 1)) * 100.0, 2) if n_rows > 0 else 0.0

        rules.append({
            "rule": "Minimum rows",
            "threshold": f">= {payload.min_rows}",
            "actual": n_rows,
            "passed": n_rows >= payload.min_rows,
        })
        rules.append({
            "rule": "Maximum missing cells (%)",
            "threshold": f"<= {payload.max_missing_pct}%",
            "actual": f"{missing_pct}%",
            "passed": missing_pct <= payload.max_missing_pct,
        })
        rules.append({
            "rule": "Maximum duplicate rows (%)",
            "threshold": f"<= {payload.max_duplicate_pct}%",
            "actual": f"{dup_pct}%",
            "passed": dup_pct <= payload.max_duplicate_pct,
        })

        for col in payload.non_negative_columns:
            if col in df.columns:
                num_s = pd.to_numeric(df[col], errors="coerce").dropna()
                neg_cnt = int((num_s < 0).sum())
                rules.append({
                    "rule": f"Non-negative: {col}",
                    "threshold": "0 negative values",
                    "actual": f"{neg_cnt} negative",
                    "passed": neg_cnt == 0,
                })

        all_passed = all(r["passed"] for r in rules)
        return {"passed": all_passed, "total_rows": n_rows, "rules": rules}

    report = await asyncio.to_thread(_check)
    state["sla_report"] = report
    session.agent2_state_json = json.dumps(sanitize_for_json(state))
    db.commit()

    record_audit_event(
        db, session_id, "agent-2", "sla_check_completed", "completed" if report["passed"] else "warning",
        details={"passed": report["passed"], "rules_count": len(report["rules"])},
    )
    return sanitize_for_json(report)
