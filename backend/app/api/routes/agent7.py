from fastapi import APIRouter, HTTPException, Depends, BackgroundTasks, UploadFile, File, Request
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from typing import Dict, Any, List, Optional
from pydantic import BaseModel
import asyncio
import io
import os
import re
import json
import zipfile
import joblib
import pandas as pd
import numpy as np

from app.database.database import get_db, SessionLocal
from app.models.dataset import AnalysisSession
from app.api.deps import get_authorized_session
from app.tools.profiling import sanitize_for_json
from app.tools.audit import record_audit_event
from app.tools.data_loader import load_dataframe
from app.agents.automl_agent import recommend_models, explain_results
from app.tools.automl import (
    get_compatible_models,
    train_supervised,
    train_unsupervised,
    decode_predictions,
    format_class_probabilities,
    train_voting_ensemble,
    improve_single_model,
    ai_interrupt_and_optimize,
)
from app.tools.diagnosis import is_model_good_enough
from app.tools.file_validation import validate_dataset_bytes
from app.tools.security import (
    ensure_path_within_roots,
    get_allowed_data_roots,
    read_upload_bounded,
    redact_internal_paths,
    safe_internal_error,
    sanitize_dataframe_for_csv,
    sanitize_download_filename,
)
from app.tools.ml_monitoring import (
    build_training_baseline,
    explain_single_prediction,
    check_single_input_drift,
    compute_batch_drift,
)

router = APIRouter()


class Agent7TrainRequest(BaseModel):
    models: List[str]


class Agent7PredictRequest(BaseModel):
    features: Dict[str, Any]


@router.get("/{session_id}/agent-7/recommend")
async def agent7_recommend(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    if not session.agent6_state_json:
        raise HTTPException(status_code=400, detail="Agent 6 config not found.")

    a6_state = json.loads(session.agent6_state_json)
    learning_type = a6_state.get("learning_type")

    problem_type = None
    if learning_type == "supervised":
        target = a6_state.get("target")
        current_path = session.combined_dataset_path
        if session.agent2_state_json:
            a2 = json.loads(session.agent2_state_json)
            current_path = a2.get("current_path", current_path)

        df = load_dataframe(current_path, usecols=[target])
        if pd.api.types.is_numeric_dtype(df[target]) and not pd.api.types.is_bool_dtype(df[target]):
            problem_type = "classification" if len(df[target].unique()) < 20 else "regression"
        else:
            problem_type = "classification"

    ai_models = await recommend_models(a6_state.get("metadata", {}), learning_type, problem_type)
    compatible = get_compatible_models(learning_type, problem_type)

    engineered_features = a6_state.get("engineered_features", [])
    raw_features = a6_state.get("raw_features") or [
        f for f in a6_state.get("features", []) if f not in set(engineered_features)
    ]

    response = {
        "learning_type": learning_type,
        "problem_type": problem_type,
        "target": a6_state.get("target"),
        "raw_features": raw_features,
        "engineered_features": engineered_features,
        "engineered_operation_ids": a6_state.get("engineered_operation_ids", []),
        "features": a6_state.get("features", []),
        "ai_recommended_models": ai_models,
        "compatible_models": compatible,
    }

    session.status = "agent_7_selection"
    session.agent7_state_json = json.dumps(response)
    db.commit()

    return response


def _record_experiment_run(
    db: Session,
    session_id: str,
    a7_state: Dict[str, Any],
    model_dict: Dict[str, Any],
) -> Optional[Any]:
    """
    Safely records a completed ML training/improvement run into ExperimentRun,
    deduplicating by session_id + artifact_path/artifact_hash so repeated
    completion events never create duplicate rows.
    """
    if not model_dict or not model_dict.get("name"):
        return None
    cv_val = model_dict.get("cv_score")
    if cv_val is not None:
        try:
            if float(cv_val) <= -900:
                return None
        except (TypeError, ValueError):
            pass

    from app.models.dataset import DatasetVersion, ExperimentRun
    from app.tools.audit import compute_file_sha256

    model_name = str(model_dict.get("name", "Unknown"))
    artifact_path = model_dict.get("path")
    artifact_hash = compute_file_sha256(artifact_path) if artifact_path and os.path.exists(artifact_path) else None

    try:
        if artifact_path:
            existing = (
                db.query(ExperimentRun)
                .filter(
                    ExperimentRun.session_id == session_id,
                    ExperimentRun.artifact_path == artifact_path,
                )
                .first()
            )
            if existing:
                return existing

        if artifact_hash:
            existing_by_hash = (
                db.query(ExperimentRun)
                .filter(
                    ExperimentRun.session_id == session_id,
                    ExperimentRun.artifact_hash == artifact_hash,
                    ExperimentRun.model_name == model_name,
                )
                .first()
            )
            if existing_by_hash:
                return existing_by_hash

        latest_ver = (
            db.query(DatasetVersion)
            .filter(DatasetVersion.session_id == session_id)
            .order_by(DatasetVersion.version_number.desc())
            .first()
        )

        run = ExperimentRun(
            session_id=session_id,
            dataset_version_id=str(latest_ver.id) if latest_ver else None,
            dataset_hash=latest_ver.file_hash if latest_ver else None,
            model_name=model_name,
            problem_type=a7_state.get("problem_type") or a7_state.get("learning_type") or "classification",
            target_column=a7_state.get("target"),
            feature_columns_json=json.dumps(a7_state.get("raw_features") or a7_state.get("features", [])),
            cv_metrics_json=json.dumps({
                "cv_score": model_dict.get("cv_score"),
                "generalization_gap": model_dict.get("generalization_gap"),
            }),
            holdout_metrics_json=json.dumps(model_dict.get("metrics") or {}),
            training_duration_sec=model_dict.get("train_time_sec"),
            artifact_path=artifact_path,
            artifact_hash=artifact_hash,
            status="completed",
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return run
    except Exception:
        db.rollback()
        return None


@router.post("/{session_id}/agent-7/train")
async def agent7_train(
    session_id: str,
    payload: Agent7TrainRequest,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    if not session.agent7_state_json:
        raise HTTPException(status_code=400, detail="Agent 7 config not found. Run recommend first.")

    a7_state = json.loads(session.agent7_state_json)
    learning_type = a7_state.get("learning_type")
    problem_type = a7_state.get("problem_type")
    features = a7_state.get("features", [])
    target = a7_state.get("target")

    current_path = session.combined_dataset_path
    if session.agent2_state_json:
        a2 = json.loads(session.agent2_state_json)
        current_path = a2.get("current_path", current_path)

    try:
        session.status = "agent_7_training"
        db.commit()

        df = load_dataframe(current_path)
        trained_models: List[Dict[str, Any]] = []
        retrain_notes: List[str] = []

        def run_models(model_list: List[str], mark_fallback: bool = False):
            for model_name in model_list:
                if learning_type == "supervised":
                    res = train_supervised(model_name, df, features, target, problem_type)
                    if res.get("retrained_count", 0) > 0:
                        atts = res.get("attempts", [])
                        base_cv = atts[0].get("cv_score", 0) if atts else res.get("cv_score", 0)
                        retrain_notes.append(
                            f"{model_name}: automatically retrained ({res.get('winning_strategy')}) -> CV improved from {base_cv:.3f} to {res['cv_score']:.3f}."
                        )
                else:
                    res = train_unsupervised(model_name, df, features)
                if mark_fallback:
                    res["is_fallback"] = True
                trained_models.append(res)

        def check_reliability(models: List[Dict[str, Any]]):
            if not models:
                return False, None
            if learning_type == "supervised":
                valid_models = [m for m in models if m.get("cv_score", -999) > -900]
                if not valid_models:
                    valid_models = models
                good_models = [
                    m for m in valid_models
                    if is_model_good_enough(
                        float(m.get("main_score", 0.0)),
                        float(m.get("cv_score", -999.0)),
                        str(m.get("status", "")),
                        problem_type or "classification",
                    )
                ]
                pool = good_models if good_models else valid_models
                b_model = max(pool, key=lambda x: (float(x.get("cv_score", -999)), -abs(float(x.get("generalization_gap", 0)))))
                return bool(good_models), b_model
            else:
                b_model = max(models, key=lambda x: float(x.get("main_score", -999)))
                return True, b_model

        def _supervised_recovery_pass():
            nonlocal trained_models, retrain_notes
            # Train ONLY the exact models the user selected (no unrequested extra models)
            run_models(payload.models)

        await asyncio.to_thread(_supervised_recovery_pass)

        is_reliable, best_model = check_reliability(trained_models)
        if not best_model and trained_models:
            best_model = max(trained_models, key=lambda x: float(x.get("cv_score", x.get("main_score", -999))))

        summary = {
            "problem": problem_type or "clustering",
            "models": [
                {"name": m["name"], "train_score": m["main_score"], "cv_score": m.get("cv_score"), "status": m["status"]}
                for m in trained_models
            ],
            "retrain_notes": retrain_notes,
        }
        explanation = await explain_results(summary)

        sample_row = {}
        if not df.empty:
            first_row = df.iloc[0]
            for f in features:
                if f in first_row:
                    val = first_row[f]
                    if pd.notna(val):
                        sample_row[f] = val.item() if hasattr(val, "item") else val
                    else:
                        sample_row[f] = ""

        baseline_profile = await asyncio.to_thread(
            build_training_baseline, df, features, problem_type
        ) if features else None

        a7_state["sample_row"] = sample_row
        a7_state["features"] = features
        a7_state["target"] = target
        a7_state["problem_type"] = problem_type
        a7_state["learning_type"] = learning_type
        a7_state["trained_models"] = trained_models
        a7_state["best_model"] = best_model
        a7_state["is_reliable"] = is_reliable
        a7_state["retrain_triggered"] = len(retrain_notes) > 0
        a7_state["retrain_notes"] = retrain_notes
        a7_state["baseline_profile"] = baseline_profile
        a7_state["explanation"] = explanation

        a7_state = sanitize_for_json(a7_state)

        session.agent7_state_json = json.dumps(a7_state)
        session.status = "agent_7_completed"
        db.commit()

        for tm in trained_models:
            _record_experiment_run(db, session_id, a7_state, tm)

        record_audit_event(
            db, session_id, "agent-7", "automl_train_completed", "completed",
            details={
                "models_trained": [m.get("name") for m in trained_models],
                "best_model": best_model.get("name") if best_model else None,
                "best_cv_score": best_model.get("cv_score") if best_model else None,
                "is_reliable": is_reliable,
                "retrain_triggered": len(retrain_notes) > 0,
                "retrain_notes": retrain_notes,
            },
        )

        return a7_state
    except Exception as e:
        session.status = "agent_7_error"
        db.commit()
        record_audit_event(
            db, session_id, "agent-7", "automl_train_failed", "error",
            details={"error": redact_internal_paths(str(e))},
        )
        raise safe_internal_error(e, "Model training failed")


async def _run_agent7_background(session_id: str, models: List[str]):
    db = SessionLocal()
    try:
        session = db.query(AnalysisSession).filter(AnalysisSession.id == session_id).first()
        if not session:
            return
        await agent7_train(session_id=session_id, payload=Agent7TrainRequest(models=models), session=session, db=db)
    except Exception:
        pass
    finally:
        db.close()


@router.post("/{session_id}/agent-7/train-async")
async def agent7_train_async(
    session_id: str,
    payload: Agent7TrainRequest,
    background_tasks: BackgroundTasks,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    if not session.agent7_state_json:
        raise HTTPException(status_code=400, detail="Agent 7 config not found. Run recommend first.")
    session.status = "agent_7_training"
    db.commit()
    background_tasks.add_task(_run_agent7_background, session_id, payload.models)
    return {"status": "agent_7_training", "session_id": session_id}


@router.get("/{session_id}/agent-7/job")
async def agent7_job_status(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):
    return {"session_id": session_id, "status": session.status}


@router.get("/{session_id}/agent-7/download/{model_id}")
async def agent7_download(
    session_id: str,
    model_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):
    if not session.agent7_state_json:
        raise HTTPException(status_code=404, detail="Agent 7 state not found.")

    a7_state = json.loads(session.agent7_state_json)
    for m in a7_state.get("trained_models", []):
        if m.get("model_id") == model_id:
            path = m.get("path")
            if path and os.path.exists(path):
                safe_path = ensure_path_within_roots(path, get_allowed_data_roots(include_models=True))
                safe_name = sanitize_download_filename(f"{m.get('name', 'model')}.pkl", "model.pkl")
                return FileResponse(safe_path, media_type="application/octet-stream", filename=safe_name)
    raise HTTPException(status_code=404, detail="Model file not found.")


@router.get("/{session_id}/agent-7/bundle/{model_id}")
async def agent7_download_bundle(
    session_id: str,
    model_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):
    """Exports a production-ready deployment ZIP containing model.joblib, predict.py, requirements, and README."""
    if not session.agent7_state_json:
        raise HTTPException(status_code=404, detail="Agent 7 state not found.")

    a7_state = json.loads(session.agent7_state_json)
    target_model = next((m for m in a7_state.get("trained_models", []) if m.get("model_id") == model_id), None)
    if not target_model:
        raise HTTPException(status_code=404, detail="Model ID not found in session.")

    path = target_model.get("path")
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Model artifact file missing.")
    path = ensure_path_within_roots(path, get_allowed_data_roots(include_models=True))

    features = a7_state.get("features", [])
    engineered_features = a7_state.get("engineered_features", [])
    raw_features = a7_state.get("raw_features") or [
        f for f in features if f not in set(engineered_features)
    ]
    engineered_op_ids = a7_state.get("engineered_operation_ids", [])
    target_col = a7_state.get("target") or "cluster"
    problem_type = a7_state.get("problem_type") or a7_state.get("learning_type") or "supervised"
    model_name = target_model.get("name", "model")
    safe_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", model_name).strip("_") or "model"

    class_labels = target_model.get("class_labels")
    predict_py = f'''"""
DataLens AI — Standalone Inference Script
Model: {model_name}
Problem Type: {problem_type}
Target: {target_col}
"""
import json
import sys
import joblib
import numpy as np
import pandas as pd

RAW_FEATURES = {json.dumps(raw_features, indent=2)}
MODEL_FEATURES = {json.dumps(features, indent=2)}
ENGINEERED_OP_IDS = {json.dumps(engineered_op_ids, indent=2)}
CLASS_LABELS = {repr(class_labels)}
PIPELINE = joblib.load("model.joblib")


def _apply_engineered_ops(df):
    if not ENGINEERED_OP_IDS:
        return df
    out = df.copy()
    for op_id in ENGINEERED_OP_IDS:
        if "::" not in op_id:
            continue
        op, col = op_id.split("::", 1)
        if col not in out.columns:
            continue
        if op == "date_parts":
            dt = pd.to_datetime(out[col], errors="coerce", format="mixed")
            if f"{{col}}_month" not in out.columns:
                out[f"{{col}}_month"] = dt.dt.month.fillna(0).astype(int)
            if f"{{col}}_dayofweek" not in out.columns:
                out[f"{{col}}_dayofweek"] = dt.dt.dayofweek.fillna(0).astype(int)
        elif op == "log1p":
            if f"{{col}}_log1p" not in out.columns:
                vals = pd.to_numeric(out[col], errors="coerce").fillna(0.0).clip(lower=0.0)
                out[f"{{col}}_log1p"] = np.log1p(vals)
    return out


def _decode_preds(preds):
    labels = CLASS_LABELS if CLASS_LABELS is not None else getattr(PIPELINE, "datalens_class_labels_", None)
    if not labels:
        return preds
    out = []
    for p in preds:
        try:
            idx = int(p)
            out.append(labels[idx] if 0 <= idx < len(labels) else p)
        except (TypeError, ValueError):
            out.append(p)
    return out


def predict_records(records):
    df = pd.DataFrame(records)
    missing_raw = [c for c in RAW_FEATURES if c not in df.columns]
    if missing_raw:
        raise ValueError(f"Missing required raw features: {{missing_raw}}")
    df = _apply_engineered_ops(df)
    missing_model = [c for c in MODEL_FEATURES if c not in df.columns]
    if missing_model:
        raise ValueError(f"Missing required model features: {{missing_model}}")
    X = df[MODEL_FEATURES]
    preds = _decode_preds(PIPELINE.predict(X).tolist())
    out = [{{"prediction": p}} for p in preds]
    if hasattr(PIPELINE, "predict_proba"):
        probs = PIPELINE.predict_proba(X)
        for i, row_prob in enumerate(probs):
            out[i]["confidence"] = round(float(max(row_prob)), 4)
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python predict.py input.csv")
        sys.exit(1)
    input_df = pd.read_csv(sys.argv[1])
    results = predict_records(input_df.to_dict(orient="records"))
    print(json.dumps(results[:10], indent=2))
'''

    reqs = "pandas>=2.0.0\nnumpy>=1.26.0\nscikit-learn>=1.4.0\njoblib>=1.3.0\n"
    readme = (
        f"# DataLens AI Model Bundle — {model_name}\n\n"
        f"- **Problem Type:** {problem_type}\n"
        f"- **Target Column:** {target_col}\n"
        f"- **CV Score:** {target_model.get('cv_score')}\n"
        f"- **Fit Status:** {target_model.get('status')}\n"
        f"- **Features:** {', '.join(features)}\n\n"
        "## Quickstart\n"
        "```bash\n"
        "pip install -r requirements_inference.txt\n"
        "python predict.py your_new_data.csv\n"
        "```\n"
    )

    fe_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "tools", "feature_engineering.py")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(path, arcname="model.joblib")
        if os.path.exists(fe_path):
            zf.writestr("app/__init__.py", "")
            zf.writestr("app/tools/__init__.py", "")
            zf.write(fe_path, arcname="app/tools/feature_engineering.py")
        zf.writestr("predict.py", predict_py)
        zf.writestr("requirements_inference.txt", reqs)
        zf.writestr("README.md", readme)
    buf.seek(0)

    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=datalens_{safe_slug}_bundle.zip"},
    )


@router.get("/{session_id}/agent-7/result")
async def agent7_result(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):
    if not session.agent7_state_json:
        raise HTTPException(status_code=404, detail="Agent 7 state not found.")

    a7_state = json.loads(session.agent7_state_json)

    sample_row: Dict[str, Any] = {}
    input_features: List[str] = a7_state.get("raw_features") or a7_state.get("features") or []

    try:
        current_path = session.combined_dataset_path
        if session.agent2_state_json:
            a2 = json.loads(session.agent2_state_json)
            current_path = a2.get("current_path", current_path)

        if current_path and os.path.exists(current_path):
            df = load_dataframe(current_path, nrows=20)
            if not df.empty:
                target_cols = [c for c in input_features if c in df.columns] or list(df.columns)
                complete_rows = df.dropna(subset=target_cols)
                if not complete_rows.empty:
                    sample_row = complete_rows.iloc[0].to_dict()
                else:
                    for col in df.columns:
                        non_null = df[col].dropna()
                        sample_row[col] = non_null.iloc[0] if not non_null.empty else ""
    except Exception:
        pass

    # Fallback to persisted training baseline_profile so autofill always has real values
    # even when the original dataset file has nulls or is unavailable after restart.
    baseline_profiles = (a7_state.get("baseline_profile") or {}).get("feature_profiles") or {}
    for col in input_features:
        val = sample_row.get(col)
        is_blank = val is None or (isinstance(val, float) and np.isnan(val)) or (isinstance(val, str) and val.strip() == "")
        if not is_blank:
            continue
        prof = baseline_profiles.get(col)
        if not prof:
            continue
        if prof.get("type") == "numeric":
            fallback = prof.get("median") if prof.get("median") is not None else prof.get("mean")
            if fallback is not None:
                sample_row[col] = fallback
        elif prof.get("type") == "categorical":
            mode_val = prof.get("mode")
            if mode_val not in (None, ""):
                sample_row[col] = mode_val
            elif prof.get("known_categories"):
                sample_row[col] = prof["known_categories"][0]

    if sample_row:
        a7_state["sample_row"] = sample_row

    return sanitize_for_json(a7_state)


def _apply_session_engineered_ops(df_in: pd.DataFrame, op_ids: List[str]) -> pd.DataFrame:
    """Applies persisted Agent 6 feature-engineering ops on raw prediction inputs when needed."""
    if not op_ids:
        return df_in
    from app.tools.ml_prep import apply_feature_engineering
    updated_df, _ = apply_feature_engineering(df_in, op_ids)
    return updated_df


def _enrich_derived_features(df_in: pd.DataFrame, pipeline: Any, op_ids: Optional[List[str]] = None) -> pd.DataFrame:
    """Computes Agent 6 ops when missing and legacy engineered features only when pipeline lacks embedded DataLensFeatureEngineer."""
    df_work = _apply_session_engineered_ops(df_in, op_ids or [])
    if "feature_engineer" in getattr(pipeline, "named_steps", {}):
        return df_work
    raw_expected = getattr(pipeline, "feature_names_in_", None)
    expected = list(raw_expected) if raw_expected is not None else []
    if not expected:
        return df_work
    df_out = df_work.copy()
    raw_cols = set(df_out.columns)
    for col in expected:
        if col in df_out.columns:
            continue
        if col.endswith("_sq") and col[:-3] in raw_cols:
            base = col[:-3]
            df_out[col] = pd.to_numeric(df_out[base], errors="coerce").fillna(0) ** 2
        elif "_x_" in col:
            parts = col.split("_x_", 1)
            if len(parts) == 2 and parts[0] in raw_cols and parts[1] in raw_cols:
                df_out[col] = pd.to_numeric(df_out[parts[0]], errors="coerce").fillna(0) * pd.to_numeric(df_out[parts[1]], errors="coerce").fillna(0)
        elif "_div_" in col:
            parts = col.split("_div_", 1)
            if len(parts) == 2 and parts[0] in raw_cols and parts[1] in raw_cols:
                denom = pd.to_numeric(df_out[parts[1]], errors="coerce").replace(0, np.nan)
                df_out[col] = (pd.to_numeric(df_out[parts[0]], errors="coerce").fillna(0) / denom).fillna(0)
        elif col.endswith("_year") and col[:-5] in raw_cols:
            df_out[col] = pd.to_datetime(df_out[col[:-5]], errors="coerce").dt.year.fillna(0)
        elif col.endswith("_month") and col[:-6] in raw_cols:
            df_out[col] = pd.to_datetime(df_out[col[:-6]], errors="coerce").dt.month.fillna(0)
        elif col.endswith("_dow") and col[:-4] in raw_cols:
            df_out[col] = pd.to_datetime(df_out[col[:-4]], errors="coerce").dt.dayofweek.fillna(0)
        elif col.endswith("_len") and col[:-4] in raw_cols:
            df_out[col] = df_out[col[:-4]].astype(str).str.len()
        elif col.endswith("_freq"):
            df_out[col] = 0.0
    return df_out


@router.post("/{session_id}/agent-7/predict/{model_id}")
async def agent7_predict(
    session_id: str,
    model_id: str,
    req: Agent7PredictRequest,
    session: AnalysisSession = Depends(get_authorized_session),
):
    if not session.agent7_state_json:
        raise HTTPException(status_code=404, detail="Agent 7 state not found.")

    a7_state = json.loads(session.agent7_state_json)
    target_model = next((m for m in a7_state.get("trained_models", []) if m.get("model_id") == model_id), None)

    if not target_model:
        raise HTTPException(status_code=404, detail="Model ID not found in session.")

    model_path = target_model.get("path")
    if not model_path or not os.path.exists(model_path):
        raise HTTPException(status_code=404, detail="Model artifact file missing.")
    model_path = ensure_path_within_roots(model_path, get_allowed_data_roots(include_models=True))

    try:
        pipeline = joblib.load(model_path)
        features = a7_state.get("features", list(req.features.keys()))
        op_ids = a7_state.get("engineered_operation_ids", [])
        df = _enrich_derived_features(pd.DataFrame([req.features]), pipeline, op_ids=op_ids)
        raw_expected = getattr(pipeline, "feature_names_in_", None)
        if raw_expected is not None:
            expected_cols = list(raw_expected)
            for col in expected_cols:
                if col not in df.columns:
                    df[col] = np.nan
            df = df[expected_cols]

        class_labels = target_model.get("class_labels")
        if hasattr(pipeline, "predict"):
            pred = pipeline.predict(df)
            decoded = decode_predictions(pipeline, pred, class_labels=class_labels)
            result: Dict[str, Any] = {"prediction": decoded[0]}
        elif hasattr(pipeline, "transform"):
            transformed = pipeline.transform(df)
            result = {"prediction": f"Transformed vector: {np.round(transformed[0], 4).tolist()}"}
        else:
            raise ValueError(
                f"The selected model ({target_model.get('name')}) does not support predictions on new data."
            )

        prob_val = None
        if hasattr(pipeline, "predict_proba"):
            proba = pipeline.predict_proba(df)
            prob_val = float(np.max(proba[0]))
            result["probability"] = prob_val
            result["class_probabilities"] = format_class_probabilities(pipeline, proba[0], class_labels=class_labels)

        baseline = a7_state.get("baseline_profile")
        result["local_explanations"] = explain_single_prediction(
            pipeline,
            df,
            features,
            baseline,
            problem_type=a7_state.get("problem_type"),
        )
        result["drift_monitoring"] = check_single_input_drift(req.features, baseline, probability=prob_val)

        return sanitize_for_json(result)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Prediction failed: {redact_internal_paths(str(e))}")


@router.post("/{session_id}/agent-7/predict-batch/{model_id}")
async def agent7_predict_batch(
    session_id: str,
    model_id: str,
    file: UploadFile = File(...),
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    """Scores an uploaded tabular dataset in batch and computes PSI/KS feature drift monitoring."""
    if not session.agent7_state_json:
        raise HTTPException(status_code=404, detail="Agent 7 state not found.")

    a7_state = json.loads(session.agent7_state_json)
    target_model = next((m for m in a7_state.get("trained_models", []) if m.get("model_id") == model_id), None)
    if not target_model:
        raise HTTPException(status_code=404, detail="Model ID not found in session.")

    model_path = target_model.get("path")
    if not model_path or not os.path.exists(model_path):
        raise HTTPException(status_code=404, detail="Model artifact file missing.")
    model_path = ensure_path_within_roots(model_path, get_allowed_data_roots(include_models=True))

    content = await read_upload_bounded(file)
    report, batch_df = validate_dataset_bytes(content, file.filename or "batch.csv", file.content_type)
    if not report["can_proceed"] or batch_df is None:
        raise HTTPException(status_code=400, detail=report.get("media_warning") or "Batch file failed safety/format validation.")

    features = a7_state.get("features", [])
    engineered_features = a7_state.get("engineered_features", [])
    raw_features = a7_state.get("raw_features") or [
        f for f in features if f not in set(engineered_features)
    ]
    missing_cols = [f for f in raw_features if f not in batch_df.columns]
    if missing_cols:
        raise HTTPException(status_code=400, detail=f"Uploaded file is missing required model feature(s): {', '.join(missing_cols[:8])}")

    # Bound batch scoring rows to keep laptop responsive
    scored_df = batch_df.head(10000).copy()
    pipeline = joblib.load(model_path)
    if not hasattr(pipeline, "predict"):
        raise HTTPException(status_code=400, detail=f"Model '{target_model.get('name')}' does not support batch prediction.")

    op_ids = a7_state.get("engineered_operation_ids", [])
    pred_input = _enrich_derived_features(scored_df, pipeline, op_ids=op_ids)
    raw_expected = getattr(pipeline, "feature_names_in_", None)
    expected_cols = list(raw_expected) if raw_expected is not None else features
    preds = pipeline.predict(pred_input[expected_cols])
    scored_df["predicted_output"] = decode_predictions(pipeline, preds, class_labels=target_model.get("class_labels"))
    if hasattr(pipeline, "predict_proba"):
        try:
            probs = pipeline.predict_proba(pred_input[expected_cols])
            scored_df["confidence"] = np.round(np.max(probs, axis=1), 4)
        except Exception:
            pass

    baseline = a7_state.get("baseline_profile")
    drift_report = compute_batch_drift(scored_df, baseline) if baseline else {"overall_status": "Unknown", "feature_reports": []}

    record_audit_event(
        db, session_id, "agent-7", "batch_predict_and_drift_check", "completed",
        details={
            "model_id": model_id,
            "filename": file.filename,
            "rows_scored": int(len(scored_df)),
            "drift_status": drift_report.get("overall_status"),
            "drifted_features": drift_report.get("drifted_features", []),
        },
    )

    return sanitize_for_json({
        "model_name": target_model.get("name"),
        "rows_scored": int(len(scored_df)),
        "drift_report": drift_report,
        "preview": scored_df.head(20).to_dict(orient="records"),
        "predictions_csv": sanitize_dataframe_for_csv(scored_df).to_csv(index=False),
    })


class Agent7ImproveRequest(BaseModel):
    models: List[str]
    use_ai_boost: bool = True


@router.post("/{session_id}/agent-7/improve")
async def agent7_improve(
    session_id: str,
    payload: Agent7ImproveRequest,
    session_obj: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    """
    Runs the ML Engineer Improvement Pipeline (feature engineering, class balancing,
    RandomizedSearchCV tuning, and optional AI-guided ensemble boost) separately for
    each user-selected model.
    """
    if not payload.models:
        raise HTTPException(status_code=400, detail="Select at least one model to improve.")

    if not session_obj.agent7_state_json:
        raise HTTPException(status_code=400, detail="Agent 7 state not found. Train models first.")

    a7_state = json.loads(session_obj.agent7_state_json)
    learning_type = a7_state.get("learning_type") or "supervised"
    problem_type = a7_state.get("problem_type") or "classification"
    features = a7_state.get("features") or []
    target = a7_state.get("target")

    current_path = session_obj.combined_dataset_path
    if session_obj.agent2_state_json:
        a2 = json.loads(session_obj.agent2_state_json)
        current_path = a2.get("current_path", current_path)

    if not current_path or not os.path.exists(current_path):
        raise HTTPException(status_code=404, detail="Dataset file not found for this session.")

    df = load_dataframe(current_path)

    if learning_type != "supervised" or not target or not features:
        raise HTTPException(status_code=400, detail="Model improvement is supported for supervised learning with a target column.")

    existing_models: List[Dict[str, Any]] = list(a7_state.get("trained_models") or [])
    retrain_notes: List[str] = list(a7_state.get("retrain_notes") or [])
    improvement_report: List[Dict[str, Any]] = []

    def _run_improvements():
        for model_name in payload.models:
            idx = next((i for i, m in enumerate(existing_models) if m.get("name") == model_name), None)
            prev_status = str(existing_models[idx].get("status", "")) if idx is not None else ""
            prev_cv = float(existing_models[idx].get("cv_score", -999)) if idx is not None else -999.0
            prev_gap = abs(float(existing_models[idx].get("generalization_gap", 0))) if idx is not None else 999.0

            improved = improve_single_model(
                model_name=model_name,
                df=df,
                features=features,
                target=target,
                problem_type=problem_type,
                strategy="ai_boost" if payload.use_ai_boost else "auto",
                prev_status=prev_status,
                prev_cv=prev_cv,
            )
            notes_str = "; ".join(improved.get("improvement_notes") or [])
            if idx is not None:
                new_cv = float(improved.get("cv_score", -999))
                new_gap = abs(float(improved.get("generalization_gap", 0)))
                gap_improved = ("Overfitting" in prev_status) and (new_gap < prev_gap - 0.01) and (new_cv >= prev_cv - 0.03)
                if new_cv > prev_cv or gap_improved or (new_cv >= prev_cv and new_gap <= prev_gap):
                    improved["prev_cv_score"] = round(prev_cv, 4)
                    improved["cv_delta"] = round(new_cv - prev_cv, 4)
                    improved["prev_gap"] = round(prev_gap, 4)
                    improved["gap_delta"] = round(prev_gap - new_gap, 4)
                    improved["just_improved"] = True
                    existing_models[idx] = improved
                    retrain_notes.append(f"Improved '{model_name}': CV {prev_cv:.3f} -> {new_cv:.3f}, Gap {prev_gap:.3f} -> {new_gap:.3f}. ({notes_str})")
                    improvement_report.append({
                        "model": model_name,
                        "before_cv": round(prev_cv, 4),
                        "after_cv": round(new_cv, 4),
                        "before_gap": round(prev_gap, 4),
                        "after_gap": round(new_gap, 4),
                        "before_status": prev_status,
                        "after_status": str(improved.get("status", "")),
                        "changed": True,
                        "notes": notes_str or "Applied feature engineering & hyperparameter tuning",
                    })
                else:
                    existing_models[idx]["improvement_notes"] = improved.get("improvement_notes") or []
                    retrain_notes.append(f"Retained original '{model_name}' (CV {prev_cv:.3f} >= tuned {new_cv:.3f}).")
                    improvement_report.append({
                        "model": model_name,
                        "before_cv": round(prev_cv, 4),
                        "after_cv": round(prev_cv, 4),
                        "before_gap": round(prev_gap, 4),
                        "after_gap": round(prev_gap, 4),
                        "before_status": prev_status,
                        "after_status": prev_status,
                        "changed": False,
                        "notes": f"Already at best CV ({prev_cv:.3f}) for this algorithm; tuned candidate scored {new_cv:.3f}.",
                    })
            else:
                improved["just_improved"] = True
                existing_models.append(improved)
                retrain_notes.append(f"Trained & improved '{model_name}': CV {improved.get('cv_score', 0):.3f}.")
                improvement_report.append({
                    "model": model_name,
                    "before_cv": 0.0,
                    "after_cv": round(float(improved.get("cv_score", 0)), 4),
                    "before_gap": 0.0,
                    "after_gap": round(abs(float(improved.get("generalization_gap", 0))), 4),
                    "before_status": "New",
                    "after_status": str(improved.get("status", "")),
                    "changed": True,
                    "notes": notes_str or "Trained & tuned",
                })

        if payload.use_ai_boost:
            valid_cvs = [float(m.get("cv_score", 0)) for m in existing_models if m.get("cv_score") is not None]
            best_cv_so_far = max(valid_cvs) if valid_cvs else 0.0
            ai_best = ai_interrupt_and_optimize(
                df=df,
                features=features,
                target=target,
                problem_type=problem_type,
                current_best_cv=best_cv_so_far,
            )
            if ai_best is not None and float(ai_best.get("cv_score", 0)) >= best_cv_so_far:
                ai_name = ai_best["name"]
                ai_idx = next((i for i, m in enumerate(existing_models) if m.get("name") == ai_name), None)
                if ai_idx is not None:
                    existing_models[ai_idx] = ai_best
                else:
                    existing_models.append(ai_best)
                ai_cv = float(ai_best.get("cv_score", 0))
                ai_gap = abs(float(ai_best.get("generalization_gap", 0)))
                retrain_notes.append(
                    f"AI Auto-Architect ({ai_name}) achieved CV={ai_cv:.3f}, Gap={ai_gap:.3f} ({ai_best.get('status')})."
                )
                improvement_report.append({
                    "model": ai_name,
                    "before_cv": round(best_cv_so_far, 4),
                    "after_cv": round(ai_cv, 4),
                    "before_gap": 0.0,
                    "after_gap": round(ai_gap, 4),
                    "before_status": "Baseline Best",
                    "after_status": str(ai_best.get("status", "")),
                    "changed": True,
                    "notes": "; ".join(ai_best.get("improvement_notes") or []),
                })

    await asyncio.to_thread(_run_improvements)

    def _rank_model(m: Dict[str, Any]) -> tuple:
        cv = float(m.get("cv_score", m.get("main_score", -999)))
        main_s = float(m.get("main_score", cv))
        metrics = m.get("metrics") or {}
        extra = float(metrics.get("roc_auc") or metrics.get("f1") or main_s)
        gap = abs(float(m.get("generalization_gap", abs(main_s - cv))))
        is_good = ("Overfitting" not in str(m.get("status", ""))) and gap <= 0.10
        composite = cv * 0.60 + main_s * 0.25 + extra * 0.15
        return (1 if is_good else 0, round(composite, 4), cv)

    best_model = max(existing_models, key=_rank_model) if existing_models else None

    summary = {
        "problem": problem_type,
        "models": [
            {"name": m["name"], "train_score": m.get("main_score"), "cv_score": m.get("cv_score"), "status": m.get("status")}
            for m in existing_models
        ],
        "retrain_notes": retrain_notes[-6:],
    }
    explanation = await explain_results(summary)

    updated_agent7 = dict(a7_state)
    updated_agent7["trained_models"] = sanitize_for_json(existing_models)
    updated_agent7["best_model"] = sanitize_for_json(best_model)
    updated_agent7["is_reliable"] = bool(
        best_model
        and "Leakage" not in str(best_model.get("status", ""))
        and float(best_model.get("cv_score", 0)) >= 0.55
    )
    updated_agent7["retrain_triggered"] = len(retrain_notes) > 0
    updated_agent7["retrain_notes"] = retrain_notes[-10:]
    updated_agent7["improvement_report"] = improvement_report
    updated_agent7["explanation"] = explanation
    updated_agent7 = sanitize_for_json(updated_agent7)
    session_obj.agent7_state_json = json.dumps(updated_agent7)
    session_obj.status = "agent_7_completed"
    db.commit()

    record_audit_event(
        db,
        session_id,
        "agent-7",
        "improve_models",
        "completed",
        details={"models": payload.models, "use_ai_boost": payload.use_ai_boost},
    )

    return sanitize_for_json(updated_agent7)


def _sse_event(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(sanitize_for_json(payload))}\n\n"


@router.get("/{session_id}/agent-7/train-stream")
async def agent7_train_stream(
    session_id: str,
    models: str,
    request: Request,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    """Streams real-time SSE progress for Agent 7 model training."""
    import uuid as _uuid

    model_list = [m.strip() for m in (models or "").split(",") if m.strip()]
    op_id = str(_uuid.uuid4())

    async def event_generator():
        try:
            yield _sse_event({
                "operation_id": op_id,
                "session_id": session_id,
                "stage": "started",
                "model_name": None,
                "progress_pct": 0,
                "message": f"Starting training for {len(model_list)} model(s)...",
            })
            if not session.agent7_state_json:
                yield _sse_event({"operation_id": op_id, "session_id": session_id, "stage": "failed", "progress_pct": 0, "error": "Agent 7 config not found. Run recommend first."})
                return
            if not model_list:
                yield _sse_event({"operation_id": op_id, "session_id": session_id, "stage": "failed", "progress_pct": 0, "error": "No models selected."})
                return

            a7_state = json.loads(session.agent7_state_json)
            learning_type = a7_state.get("learning_type")
            problem_type = a7_state.get("problem_type")
            features = a7_state.get("features", [])
            target = a7_state.get("target")

            current_path = session.combined_dataset_path
            if session.agent2_state_json:
                a2 = json.loads(session.agent2_state_json)
                current_path = a2.get("current_path", current_path)

            if not current_path or not os.path.exists(current_path):
                yield _sse_event({"operation_id": op_id, "session_id": session_id, "stage": "failed", "progress_pct": 0, "error": "Dataset file not found."})
                return

            yield _sse_event({
                "operation_id": op_id,
                "session_id": session_id,
                "stage": "dataset_validated",
                "model_name": None,
                "progress_pct": 10,
                "message": "Dataset validated. Loading records...",
            })
            df = await asyncio.to_thread(load_dataframe, current_path)

            trained_models: List[Dict[str, Any]] = []
            retrain_notes: List[str] = []
            total = max(len(model_list), 1)

            for idx, model_name in enumerate(model_list):
                if await request.is_disconnected():
                    return
                start_pct = 10 + int((idx / total) * 75)
                yield _sse_event({
                    "operation_id": op_id,
                    "session_id": session_id,
                    "stage": "training_model",
                    "model_name": model_name,
                    "progress_pct": start_pct,
                    "message": f"Training & cross-validating {model_name} ({idx + 1}/{total})...",
                })
                if learning_type == "supervised":
                    res = await asyncio.to_thread(train_supervised, model_name, df, features, target, problem_type)
                else:
                    res = await asyncio.to_thread(train_unsupervised, model_name, df, features)
                trained_models.append(res)

                done_pct = 10 + int(((idx + 1) / total) * 75)
                yield _sse_event({
                    "operation_id": op_id,
                    "session_id": session_id,
                    "stage": "model_evaluated",
                    "model_name": model_name,
                    "progress_pct": done_pct,
                    "message": f"Completed {model_name} (CV={res.get('cv_score', res.get('main_score'))}).",
                })

            if await request.is_disconnected():
                return

            best_model = max(
                trained_models,
                key=lambda x: float(x.get("cv_score", x.get("main_score", -999))),
            ) if trained_models else None
            is_reliable = bool(
                best_model
                and "Leakage" not in str(best_model.get("status", ""))
                and (learning_type != "supervised" or float(best_model.get("cv_score", 0)) >= 0.55)
            )

            yield _sse_event({
                "operation_id": op_id,
                "session_id": session_id,
                "stage": "saving_results",
                "model_name": best_model.get("name") if best_model else None,
                "progress_pct": 92,
                "message": "Saving baseline distribution & AI explanation...",
            })

            summary = {
                "problem": problem_type or "clustering",
                "models": [
                    {"name": m["name"], "train_score": m["main_score"], "cv_score": m.get("cv_score"), "status": m["status"]}
                    for m in trained_models
                ],
                "retrain_notes": retrain_notes,
            }
            explanation = await explain_results(summary)
            baseline_profile = await asyncio.to_thread(build_training_baseline, df, features)

            a7_state["target"] = target
            a7_state["problem_type"] = problem_type
            a7_state["learning_type"] = learning_type
            a7_state["trained_models"] = trained_models
            a7_state["best_model"] = best_model
            a7_state["is_reliable"] = is_reliable
            a7_state["retrain_triggered"] = len(retrain_notes) > 0
            a7_state["retrain_notes"] = retrain_notes
            a7_state["baseline_profile"] = baseline_profile
            a7_state["explanation"] = explanation
            a7_state = sanitize_for_json(a7_state)

            session.agent7_state_json = json.dumps(a7_state)
            session.status = "agent_7_completed"
            db.commit()

            for tm in trained_models:
                _record_experiment_run(db, session_id, a7_state, tm)

            record_audit_event(
                db, session_id, "agent-7", "automl_train_stream_completed", "completed",
                details={"models_trained": [m.get("name") for m in trained_models]},
            )

            yield _sse_event({
                "operation_id": op_id,
                "session_id": session_id,
                "stage": "completed",
                "model_name": best_model.get("name") if best_model else None,
                "progress_pct": 100,
                "message": "Training completed successfully.",
                "result": a7_state,
            })
        except Exception as exc:
            yield _sse_event({
                "operation_id": op_id,
                "session_id": session_id,
                "stage": "failed",
                "progress_pct": 0,
                "error": str(exc),
            })

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/{session_id}/agent-7/improve-stream")
async def agent7_improve_stream(
    session_id: str,
    models: str,
    request: Request,
    use_ai_boost: bool = True,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    """Streams real-time SSE progress for Agent 7 per-model improvement & AI Auto-Architect."""
    import uuid as _uuid

    model_list = [m.strip() for m in (models or "").split(",") if m.strip()]
    op_id = str(_uuid.uuid4())

    async def event_generator():
        try:
            yield _sse_event({
                "operation_id": op_id,
                "session_id": session_id,
                "stage": "started",
                "model_name": None,
                "progress_pct": 0,
                "message": f"Starting improvement for {len(model_list)} model(s)...",
            })
            if not session.agent7_state_json:
                yield _sse_event({"operation_id": op_id, "session_id": session_id, "stage": "failed", "progress_pct": 0, "error": "Agent 7 state not found."})
                return
            if not model_list:
                yield _sse_event({"operation_id": op_id, "session_id": session_id, "stage": "failed", "progress_pct": 0, "error": "Select at least one model to improve."})
                return

            a7_state = json.loads(session.agent7_state_json)
            learning_type = a7_state.get("learning_type") or "supervised"
            problem_type = a7_state.get("problem_type") or "classification"
            features = a7_state.get("features") or []
            target = a7_state.get("target")

            current_path = session.combined_dataset_path
            if session.agent2_state_json:
                a2 = json.loads(session.agent2_state_json)
                current_path = a2.get("current_path", current_path)

            if not current_path or not os.path.exists(current_path):
                yield _sse_event({"operation_id": op_id, "session_id": session_id, "stage": "failed", "progress_pct": 0, "error": "Dataset file not found."})
                return

            df = await asyncio.to_thread(load_dataframe, current_path)
            existing_models: List[Dict[str, Any]] = list(a7_state.get("trained_models") or [])
            retrain_notes: List[str] = list(a7_state.get("retrain_notes") or [])
            improvement_report: List[Dict[str, Any]] = []
            total_steps = len(model_list) + (1 if use_ai_boost else 0)

            for idx, model_name in enumerate(model_list):
                if await request.is_disconnected():
                    return
                pct = 10 + int((idx / max(total_steps, 1)) * 75)
                yield _sse_event({
                    "operation_id": op_id,
                    "session_id": session_id,
                    "stage": "optimizing_model",
                    "model_name": model_name,
                    "progress_pct": pct,
                    "message": f"Optimizing {model_name} (Feature Engineering + Tuning)...",
                })

                m_idx = next((i for i, m in enumerate(existing_models) if m.get("name") == model_name), None)
                prev_status = str(existing_models[m_idx].get("status", "")) if m_idx is not None else ""
                prev_cv = float(existing_models[m_idx].get("cv_score", -999)) if m_idx is not None else -999.0
                prev_gap = abs(float(existing_models[m_idx].get("generalization_gap", 0))) if m_idx is not None else 999.0

                improved = await asyncio.to_thread(
                    improve_single_model,
                    model_name, df, features, target, problem_type,
                    "ai_boost" if use_ai_boost else "auto", prev_status, prev_cv,
                )
                notes_str = "; ".join(improved.get("improvement_notes") or [])
                if m_idx is not None:
                    new_cv = float(improved.get("cv_score", -999))
                    new_gap = abs(float(improved.get("generalization_gap", 0)))
                    gap_improved = ("Overfitting" in prev_status) and (new_gap < prev_gap - 0.01) and (new_cv >= prev_cv - 0.03)
                    if new_cv > prev_cv or gap_improved or (new_cv >= prev_cv and new_gap <= prev_gap):
                        improved["prev_cv_score"] = round(prev_cv, 4)
                        improved["cv_delta"] = round(new_cv - prev_cv, 4)
                        improved["prev_gap"] = round(prev_gap, 4)
                        improved["gap_delta"] = round(prev_gap - new_gap, 4)
                        improved["just_improved"] = True
                        existing_models[m_idx] = improved
                        improvement_report.append({
                            "model": model_name, "before_cv": round(prev_cv, 4), "after_cv": round(new_cv, 4),
                            "before_gap": round(prev_gap, 4), "after_gap": round(new_gap, 4),
                            "before_status": prev_status, "after_status": str(improved.get("status", "")),
                            "changed": True, "notes": notes_str or "Applied feature engineering & tuning",
                        })
                    else:
                        improvement_report.append({
                            "model": model_name, "before_cv": round(prev_cv, 4), "after_cv": round(prev_cv, 4),
                            "before_gap": round(prev_gap, 4), "after_gap": round(prev_gap, 4),
                            "before_status": prev_status, "after_status": prev_status,
                            "changed": False, "notes": f"Already at best CV ({prev_cv:.3f}).",
                        })

            if use_ai_boost:
                if await request.is_disconnected():
                    return
                yield _sse_event({
                    "operation_id": op_id,
                    "session_id": session_id,
                    "stage": "ai_architect",
                    "model_name": "AI Auto-Architect",
                    "progress_pct": 85,
                    "message": "Running AI Auto-Architect Good-Fit optimization...",
                })
                valid_cvs = [float(m.get("cv_score", 0)) for m in existing_models if m.get("cv_score") is not None]
                best_cv_so_far = max(valid_cvs) if valid_cvs else 0.0
                ai_best = await asyncio.to_thread(ai_interrupt_and_optimize, df, features, target, problem_type, best_cv_so_far)
                if ai_best is not None and float(ai_best.get("cv_score", 0)) >= best_cv_so_far:
                    ai_name = ai_best["name"]
                    ai_idx = next((i for i, m in enumerate(existing_models) if m.get("name") == ai_name), None)
                    if ai_idx is not None:
                        existing_models[ai_idx] = ai_best
                    else:
                        existing_models.append(ai_best)
                    improvement_report.append({
                        "model": ai_name, "before_cv": round(best_cv_so_far, 4),
                        "after_cv": round(float(ai_best.get("cv_score", 0)), 4),
                        "before_gap": 0.0, "after_gap": round(abs(float(ai_best.get("generalization_gap", 0))), 4),
                        "before_status": "Baseline Best", "after_status": str(ai_best.get("status", "")),
                        "changed": True, "notes": "; ".join(ai_best.get("improvement_notes") or []),
                    })

            best_model = max(existing_models, key=lambda x: float(x.get("cv_score", x.get("main_score", -999)))) if existing_models else None
            updated_agent7 = dict(a7_state)
            updated_agent7["trained_models"] = sanitize_for_json(existing_models)
            updated_agent7["best_model"] = sanitize_for_json(best_model)
            updated_agent7["is_reliable"] = bool(best_model and "Leakage" not in str(best_model.get("status", "")) and float(best_model.get("cv_score", 0)) >= 0.55)
            updated_agent7["retrain_notes"] = retrain_notes[-10:]
            updated_agent7["improvement_report"] = improvement_report
            updated_agent7 = sanitize_for_json(updated_agent7)
            session.agent7_state_json = json.dumps(updated_agent7)
            session.status = "agent_7_completed"
            db.commit()

            for tm in existing_models:
                _record_experiment_run(db, session_id, updated_agent7, tm)

            yield _sse_event({
                "operation_id": op_id,
                "session_id": session_id,
                "stage": "completed",
                "model_name": best_model.get("name") if best_model else None,
                "progress_pct": 100,
                "message": "Model improvement completed.",
                "result": updated_agent7,
            })
        except Exception as exc:
            yield _sse_event({
                "operation_id": op_id,
                "session_id": session_id,
                "stage": "failed",
                "progress_pct": 0,
                "error": str(exc),
            })

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/{session_id}/agent-7/explain/{model_id}")
async def agent7_explain_global(
    session_id: str,
    model_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):
    """Computes global SHAP feature importance for the fitted model pipeline."""
    from app.tools.shap_explainer import compute_global_shap

    if not session.agent7_state_json:
        raise HTTPException(status_code=404, detail="Agent 7 state not found.")
    a7_state = json.loads(session.agent7_state_json)
    target_model = next((m for m in a7_state.get("trained_models", []) if m.get("model_id") == model_id), None)
    if not target_model:
        raise HTTPException(status_code=404, detail="Model ID not found in session.")
    model_path = target_model.get("path")
    if not model_path or not os.path.exists(model_path):
        raise HTTPException(status_code=404, detail="Model artifact file missing.")
    model_path = ensure_path_within_roots(model_path, get_allowed_data_roots(include_models=True))

    current_path = session.combined_dataset_path
    if session.agent2_state_json:
        a2 = json.loads(session.agent2_state_json)
        current_path = a2.get("current_path", current_path)
    if not current_path or not os.path.exists(current_path):
        raise HTTPException(status_code=404, detail="Dataset file not found.")

    df = await asyncio.to_thread(load_dataframe, current_path)
    pipeline = await asyncio.to_thread(joblib.load, model_path)
    features = a7_state.get("features", [])
    problem_type = a7_state.get("problem_type") or "classification"

    res = await asyncio.to_thread(compute_global_shap, pipeline, df, features, problem_type)
    res["model_id"] = model_id
    res["model_name"] = target_model.get("name")
    return sanitize_for_json(res)


class LocalExplainRequest(BaseModel):
    features: Dict[str, Any]


@router.post("/{session_id}/agent-7/explain-local/{model_id}")
async def agent7_explain_local(
    session_id: str,
    model_id: str,
    req: LocalExplainRequest,
    session: AnalysisSession = Depends(get_authorized_session),
):
    """Computes local SHAP contributions for a single prediction."""
    from app.tools.shap_explainer import compute_local_shap

    if not session.agent7_state_json:
        raise HTTPException(status_code=404, detail="Agent 7 state not found.")
    a7_state = json.loads(session.agent7_state_json)
    target_model = next((m for m in a7_state.get("trained_models", []) if m.get("model_id") == model_id), None)
    if not target_model:
        raise HTTPException(status_code=404, detail="Model ID not found in session.")
    model_path = target_model.get("path")
    if not model_path or not os.path.exists(model_path):
        raise HTTPException(status_code=404, detail="Model artifact file missing.")
    model_path = ensure_path_within_roots(model_path, get_allowed_data_roots(include_models=True))

    current_path = session.combined_dataset_path
    if session.agent2_state_json:
        a2 = json.loads(session.agent2_state_json)
        current_path = a2.get("current_path", current_path)
    if not current_path or not os.path.exists(current_path):
        raise HTTPException(status_code=404, detail="Dataset file not found.")

    df = await asyncio.to_thread(load_dataframe, current_path)
    pipeline = await asyncio.to_thread(joblib.load, model_path)
    features = a7_state.get("features", list(req.features.keys()))
    problem_type = a7_state.get("problem_type") or "classification"

    res = await asyncio.to_thread(compute_local_shap, pipeline, df, req.features, features, problem_type)
    res["model_id"] = model_id
    res["model_name"] = target_model.get("name")
    return sanitize_for_json(res)


@router.get("/{session_id}/agent-7/drift-baseline")
async def agent7_drift_baseline(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):
    """Returns the stored training baseline distribution summary for the Data Drift Dashboard."""
    if not session.agent7_state_json:
        raise HTTPException(status_code=404, detail="Agent 7 state not found.")
    a7_state = json.loads(session.agent7_state_json)
    baseline = a7_state.get("baseline_profile")
    if not baseline:
        raise HTTPException(status_code=404, detail="Baseline distribution not found. Train a model first.")
    return sanitize_for_json({
        "session_id": session_id,
        "best_model": (a7_state.get("best_model") or {}).get("name"),
        "baseline_profile": baseline,
        "thresholds": {
            "psi_stable": "< 0.10",
            "psi_moderate": "0.10 - 0.25",
            "psi_significant": ">= 0.25",
            "ks_p_value_alert": "< 0.05 (numerical features only)",
            "note": "Statistical distribution drift does not automatically mean model accuracy has degraded.",
        },
    })


class BenchmarkRunRequest(BaseModel):
    dataset_id: str
    algorithms: Optional[List[str]] = None
    cv_folds: int = 5
    random_seed: int = 42
    test_size: float = 0.2


@router.get("/benchmarks/datasets")
async def get_benchmark_datasets():
    from app.tools.benchmarking import list_golden_datasets
    return list_golden_datasets()


@router.post("/benchmarks/run")
async def run_benchmark_endpoint(req: BenchmarkRunRequest):
    from app.tools.benchmarking import run_golden_benchmark
    try:
        record = await asyncio.to_thread(
            run_golden_benchmark,
            req.dataset_id,
            req.algorithms,
            req.cv_folds,
            req.random_seed,
            req.test_size,
        )
        return sanitize_for_json(record)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/benchmarks/history")
async def get_benchmark_history():
    from app.tools.benchmarking import load_benchmark_history
    return sanitize_for_json(load_benchmark_history())


@router.get("/{session_id}/experiments")
async def list_session_experiments(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    from app.models.dataset import ExperimentRun
    runs = (
        db.query(ExperimentRun)
        .filter(ExperimentRun.session_id == session_id)
        .order_by(ExperimentRun.created_at.desc())
        .all()
    )
    return [
        {
            "experiment_id": r.id,
            "session_id": r.session_id,
            "dataset_version_id": r.dataset_version_id,
            "dataset_hash": r.dataset_hash,
            "model_name": r.model_name,
            "problem_type": r.problem_type,
            "target_column": r.target_column,
            "feature_columns": json.loads(r.feature_columns_json) if r.feature_columns_json else [],
            "cv_metrics": json.loads(r.cv_metrics_json) if r.cv_metrics_json else {},
            "holdout_metrics": json.loads(r.holdout_metrics_json) if r.holdout_metrics_json else {},
            "training_duration_sec": r.training_duration_sec,
            "artifact_path": r.artifact_path,
            "artifact_hash": r.artifact_hash,
            "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in runs
    ]


@router.post("/{session_id}/experiments/record/{model_id}")
async def record_session_experiment(
    session_id: str,
    model_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    if not session.agent7_state_json:
        raise HTTPException(status_code=404, detail="Agent 7 state not found.")
    a7_state = json.loads(session.agent7_state_json)
    m = next((x for x in a7_state.get("trained_models", []) if x.get("model_id") == model_id), None)
    if not m:
        raise HTTPException(status_code=404, detail="Model ID not found in session.")
    run = _record_experiment_run(db, session_id, a7_state, m)
    if not run:
        raise HTTPException(status_code=500, detail="Failed to record experiment run.")
    return {"experiment_id": run.id, "model_name": run.model_name, "artifact_hash": run.artifact_hash, "status": run.status}


@router.get("/{session_id}/experiments/compare")
async def compare_session_experiments(
    session_id: str,
    ids: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    from app.models.dataset import ExperimentRun
    id_list = [x.strip() for x in (ids or "").split(",") if x.strip()]
    if len(id_list) < 2:
        raise HTTPException(status_code=400, detail="Provide at least two experiment IDs to compare.")
    runs = (
        db.query(ExperimentRun)
        .filter(ExperimentRun.session_id == session_id, ExperimentRun.id.in_(id_list))
        .all()
    )
    if len(runs) < 2:
        raise HTTPException(status_code=404, detail="Matching experiments not found for this session.")

    problem_types = {r.problem_type for r in runs}
    targets = {r.target_column for r in runs}
    comparable = len(problem_types) == 1 and len(targets) == 1
    return {
        "comparable": comparable,
        "warning": None if comparable else "Experiments have different problem types or target columns and are not directly comparable.",
        "runs": [
            {
                "experiment_id": r.id,
                "model_name": r.model_name,
                "problem_type": r.problem_type,
                "target_column": r.target_column,
                "cv_metrics": json.loads(r.cv_metrics_json) if r.cv_metrics_json else {},
                "holdout_metrics": json.loads(r.holdout_metrics_json) if r.holdout_metrics_json else {},
                "training_duration_sec": r.training_duration_sec,
                "artifact_hash": r.artifact_hash,
            }
            for r in runs
        ],
    }


@router.get("/{session_id}/lineage/full")
async def get_session_lineage(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    """Returns end-to-end dataset-to-model lineage, audit events, experiments, and SHA-256 integrity checks."""
    from app.models.dataset import DatasetVersion, AuditLog, ExperimentRun
    from app.tools.audit import compute_file_sha256

    versions = db.query(DatasetVersion).filter(DatasetVersion.session_id == session_id).order_by(DatasetVersion.version_number.asc()).all()
    audits = db.query(AuditLog).filter(AuditLog.session_id == session_id).order_by(AuditLog.created_at.asc()).all()
    experiments = db.query(ExperimentRun).filter(ExperimentRun.session_id == session_id).order_by(ExperimentRun.created_at.asc()).all()

    integrity_checks = []
    for exp in experiments:
        actual_hash = compute_file_sha256(exp.artifact_path) if exp.artifact_path and os.path.exists(exp.artifact_path) else None
        if not exp.artifact_hash or not actual_hash:
            status = "unavailable"
        elif actual_hash == exp.artifact_hash:
            status = "verified"
        else:
            status = "failed"
        integrity_checks.append({
            "experiment_id": exp.id,
            "model_name": exp.model_name,
            "recorded_hash": exp.artifact_hash,
            "computed_hash": actual_hash,
            "integrity_status": status,
        })

    return sanitize_for_json({
        "session_id": session_id,
        "integrity_note": "SHA-256 hashes verify file integrity against tampering/corruption, not cryptographic identity.",
        "dataset_versions": [
            {"version": v.version_number, "path": v.file_path, "sha256": v.sha256_hash, "created_at": v.created_at.isoformat() if v.created_at else None}
            for v in versions
        ],
        "audit_events": [
            {"id": a.id, "agent": a.agent_name, "action": a.action, "status": a.status, "created_at": a.created_at.isoformat() if a.created_at else None}
            for a in audits
        ],
        "experiments": [
            {"experiment_id": e.id, "model_name": e.model_name, "problem_type": e.problem_type, "artifact_hash": e.artifact_hash, "status": e.status}
            for e in experiments
        ],
        "integrity_checks": integrity_checks,
    })


class ExperimentPromoteRequest(BaseModel):
    stage: str = "champion"  # champion | challenger | archived


@router.post("/{session_id}/experiments/{experiment_id}/promote")
async def promote_experiment_run(
    session_id: str,
    experiment_id: str,
    payload: ExperimentPromoteRequest,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    """Promotes or archives an ExperimentRun (Champion / Challenger model governance)."""
    from app.models.dataset import ExperimentRun

    stage = (payload.stage or "").strip().lower()
    if stage not in {"champion", "challenger", "archived"}:
        raise HTTPException(status_code=400, detail="Stage must be one of: champion, challenger, archived.")

    run = (
        db.query(ExperimentRun)
        .filter(ExperimentRun.id == experiment_id, ExperimentRun.session_id == session_id)
        .first()
    )
    if not run:
        raise HTTPException(status_code=404, detail="Experiment run not found.")

    if stage == "champion":
        # Demote any existing champion in this session to challenger atomically
        prev_champs = (
            db.query(ExperimentRun)
            .filter(
                ExperimentRun.session_id == session_id,
                ExperimentRun.status == "champion",
                ExperimentRun.id != experiment_id,
            )
            .all()
        )
        for pc in prev_champs:
            pc.status = "challenger"

    run.status = stage
    db.commit()
    db.refresh(run)

    record_audit_event(
        db, session_id, "agent-7", f"experiment_{stage}", "completed",
        details={"experiment_id": run.id, "model_name": run.model_name, "stage": stage},
    )

    return sanitize_for_json({
        "experiment_id": run.id,
        "model_name": run.model_name,
        "status": run.status,
    })


@router.get("/{session_id}/agent-7/error-analysis/{model_id}")
async def agent7_error_analysis(
    session_id: str,
    model_id: str,
    limit: int = 15,
    session: AnalysisSession = Depends(get_authorized_session),
):
    """Returns worst misclassified rows (classification) or largest residual errors (regression)."""
    from app.tools.diagnosis import prepare_supervised_xy

    if not session.agent7_state_json:
        raise HTTPException(status_code=404, detail="Agent 7 state not found.")
    a7_state = json.loads(session.agent7_state_json)
    problem_type = a7_state.get("problem_type")
    if problem_type not in {"classification", "regression"}:
        raise HTTPException(status_code=400, detail="Error analysis is supported for supervised models only.")

    target_model = next((m for m in a7_state.get("trained_models", []) if m.get("model_id") == model_id), None)
    if not target_model:
        raise HTTPException(status_code=404, detail="Model ID not found in session.")

    model_path = target_model.get("path")
    if not model_path or not os.path.exists(model_path):
        raise HTTPException(status_code=404, detail="Model artifact file missing.")
    model_path = ensure_path_within_roots(model_path, get_allowed_data_roots(include_models=True))

    current_path = session.combined_dataset_path
    if session.agent2_state_json:
        a2 = json.loads(session.agent2_state_json)
        current_path = a2.get("current_path", current_path)
    if not current_path or not os.path.exists(current_path):
        raise HTTPException(status_code=404, detail="Dataset file not found.")

    features = a7_state.get("features", [])
    raw_features = a7_state.get("raw_features") or features
    target = a7_state.get("target")
    safe_limit = max(5, min(int(limit or 15), 50))

    def _compute():
        df = load_dataframe(current_path)
        if len(df) > 2000:
            df = df.sample(n=2000, random_state=42)
        X, y, class_labels, _ = prepare_supervised_xy(df, features, target, problem_type)
        pipeline = joblib.load(model_path)
        preds = pipeline.predict(X)

        items: List[Dict[str, Any]] = []
        total_eval = int(len(X))

        if problem_type == "classification":
            actual_labels = decode_predictions(pipeline, y, class_labels=target_model.get("class_labels") or class_labels)
            pred_labels = decode_predictions(pipeline, preds, class_labels=target_model.get("class_labels") or class_labels)
            probs = None
            if hasattr(pipeline, "predict_proba"):
                try:
                    probs = pipeline.predict_proba(X)
                except Exception:
                    probs = None

            wrong_rows = []
            for i in range(total_eval):
                if actual_labels[i] != pred_labels[i]:
                    conf = round(float(np.max(probs[i])), 4) if probs is not None else None
                    row_vals = {rf: (X.iloc[i][rf].item() if hasattr(X.iloc[i][rf], "item") else X.iloc[i][rf]) for rf in raw_features if rf in X.columns}
                    wrong_rows.append({
                        "row_index": int(X.index[i]),
                        "actual": actual_labels[i],
                        "predicted": pred_labels[i],
                        "confidence": conf,
                        "features": row_vals,
                    })
            wrong_rows.sort(key=lambda r: (r["confidence"] if r["confidence"] is not None else 0.0), reverse=True)
            total_errors = len(wrong_rows)
            items = wrong_rows[:safe_limit]
        else:
            err_rows = []
            for i in range(total_eval):
                act = float(y[i])
                prd = float(preds[i])
                abs_e = abs(act - prd)
                row_vals = {rf: (X.iloc[i][rf].item() if hasattr(X.iloc[i][rf], "item") else X.iloc[i][rf]) for rf in raw_features if rf in X.columns}
                err_rows.append({
                    "row_index": int(X.index[i]),
                    "actual": round(act, 4),
                    "predicted": round(prd, 4),
                    "abs_error": round(abs_e, 4),
                    "residual": round(act - prd, 4),
                    "features": row_vals,
                })
            err_rows.sort(key=lambda r: r["abs_error"], reverse=True)
            total_errors = len(err_rows)
            items = err_rows[:safe_limit]

        return {
            "model_id": model_id,
            "model_name": target_model.get("name"),
            "problem_type": problem_type,
            "total_evaluated": total_eval,
            "total_errors": total_errors,
            "error_rate": round(total_errors / max(total_eval, 1), 4) if problem_type == "classification" else None,
            "raw_features": raw_features[:6],
            "items": items,
        }

    result = await asyncio.to_thread(_compute)
    return sanitize_for_json(result)
