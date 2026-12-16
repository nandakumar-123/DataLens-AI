from fastapi import APIRouter, HTTPException, Depends, BackgroundTasks, UploadFile, File
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from typing import Dict, Any, List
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
from app.agents.automl_agent import recommend_models, explain_results
from app.tools.automl import (
    get_compatible_models,
    train_supervised,
    train_unsupervised,
    train_voting_ensemble,
    improve_single_model,
    ai_interrupt_and_optimize,
)
from app.tools.diagnosis import is_model_good_enough
from app.tools.file_validation import validate_dataset_bytes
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

        df = pd.read_csv(current_path, usecols=[target], low_memory=False)
        if pd.api.types.is_numeric_dtype(df[target]) and not pd.api.types.is_bool_dtype(df[target]):
            problem_type = "classification" if len(df[target].unique()) < 20 else "regression"
        else:
            problem_type = "classification"

    ai_models = await recommend_models(a6_state.get("metadata", {}), learning_type, problem_type)
    compatible = get_compatible_models(learning_type, problem_type)

    response = {
        "learning_type": learning_type,
        "problem_type": problem_type,
        "target": a6_state.get("target"),
        "features": a6_state.get("features", []),
        "ai_recommended_models": ai_models,
        "compatible_models": compatible,
    }

    session.status = "agent_7_selection"
    session.agent7_state_json = json.dumps(response)
    db.commit()

    return response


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

        df = pd.read_csv(current_path, low_memory=False)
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
            details={"error": str(e)},
        )
        raise HTTPException(status_code=500, detail=str(e))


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
                return FileResponse(path, media_type="application/octet-stream", filename=f"{m.get('name')}.pkl")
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

    features = a7_state.get("features", [])
    target_col = a7_state.get("target") or "cluster"
    problem_type = a7_state.get("problem_type") or a7_state.get("learning_type") or "supervised"
    model_name = target_model.get("name", "model")
    safe_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", model_name).strip("_") or "model"

    predict_py = f'''"""
DataLens AI — Standalone Inference Script
Model: {model_name}
Problem Type: {problem_type}
Target: {target_col}
"""
import json
import sys
import joblib
import pandas as pd

FEATURES = {json.dumps(features, indent=2)}
PIPELINE = joblib.load("model.joblib")


def predict_records(records):
    df = pd.DataFrame(records)
    missing = [c for c in FEATURES if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required features: {{missing}}")
    X = df[FEATURES]
    preds = PIPELINE.predict(X).tolist()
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

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(path, arcname="model.joblib")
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

    try:
        current_path = session.combined_dataset_path
        if session.agent2_state_json:
            a2 = json.loads(session.agent2_state_json)
            current_path = a2.get("current_path", current_path)

        if current_path and os.path.exists(current_path):
            df = pd.read_csv(current_path, nrows=1).fillna("")
            a7_state["sample_row"] = df.iloc[0].to_dict()
    except Exception:
        pass

    return sanitize_for_json(a7_state)


def _enrich_derived_features(df_in: pd.DataFrame, pipeline: Any) -> pd.DataFrame:
    """Computes any engineered features (_sq, _x_, _div_, _year, _month, _dow, _len, _freq) expected by an improved pipeline."""
    raw_expected = getattr(pipeline, "feature_names_in_", None)
    expected = list(raw_expected) if raw_expected is not None else []
    if not expected:
        return df_in
    df_out = df_in.copy()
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

    try:
        pipeline = joblib.load(model_path)
        features = a7_state.get("features", list(req.features.keys()))
        df = _enrich_derived_features(pd.DataFrame([req.features]), pipeline)

        if hasattr(pipeline, "predict"):
            pred = pipeline.predict(df)
            result: Dict[str, Any] = {"prediction": pred[0]}
            if hasattr(result["prediction"], "item"):
                result["prediction"] = result["prediction"].item()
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
        raise HTTPException(status_code=400, detail=f"Prediction failed: {str(e)}")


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

    content = await file.read()
    report, batch_df = validate_dataset_bytes(content, file.filename or "batch.csv", file.content_type)
    if not report["can_proceed"] or batch_df is None:
        raise HTTPException(status_code=400, detail=report.get("media_warning") or "Batch file failed safety/format validation.")

    features = a7_state.get("features", [])
    missing_cols = [f for f in features if f not in batch_df.columns]
    if missing_cols:
        raise HTTPException(status_code=400, detail=f"Uploaded file is missing required model feature(s): {', '.join(missing_cols[:8])}")

    # Bound batch scoring rows to keep laptop responsive
    scored_df = batch_df.head(10000).copy()
    pipeline = joblib.load(model_path)
    if not hasattr(pipeline, "predict"):
        raise HTTPException(status_code=400, detail=f"Model '{target_model.get('name')}' does not support batch prediction.")

    pred_input = _enrich_derived_features(scored_df, pipeline)
    raw_expected = getattr(pipeline, "feature_names_in_", None)
    expected_cols = list(raw_expected) if raw_expected is not None else features
    preds = pipeline.predict(pred_input[expected_cols])
    scored_df["predicted_output"] = preds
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
        "predictions_csv": scored_df.to_csv(index=False),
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

    df = pd.read_parquet(current_path) if current_path.endswith(".parquet") else pd.read_csv(current_path, low_memory=False)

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
