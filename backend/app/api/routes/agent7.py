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
            run_models(payload.models)
            reliable, best_m = check_reliability(trained_models)

            # Stage 3 Auto-Retrain Recovery: if user's chosen models didn't achieve reliable generalization,
            # automatically escalate to up to 2 diverse strong tabular algorithms + optional Voting Ensemble.
            if (
                not reliable
                and learning_type == "supervised"
                and best_m is not None
                and "Leakage" not in str(best_m.get("status", ""))
            ):
                initial_best_cv = float(best_m.get("cv_score", -999))
                all_compatible = get_compatible_models(learning_type, problem_type)
                tried_names = {m["name"] for m in trained_models}
                remaining = [m for m in all_compatible if m not in tried_names]
                preferred = (
                    ["HistGradientBoosting", "Extra Trees", "Random Forest", "Gradient Boosting", "Logistic Regression"]
                    if problem_type == "classification"
                    else ["HistGradientBoosting Regressor", "Extra Trees Regressor", "Random Forest Regressor", "Gradient Boosting Regressor", "Ridge"]
                )
                candidates = [p for p in preferred if p in remaining][:2]
                if not candidates and remaining:
                    candidates = remaining[:2]

                retrain_notes.append(
                    f"Initial model '{best_m['name']}' did not reach target generalization ({best_m['status']}, CV={initial_best_cv:.3f}). Triggered automatic model-switching retrain."
                )

                for cand in candidates:
                    run_models([cand], mark_fallback=True)
                    reliable, best_m = check_reliability(trained_models)
                    if reliable:
                        break

                # Try Voting Ensemble over top distinct single models if still borderline
                if not reliable:
                    ranked = sorted(
                        [m for m in trained_models if m.get("cv_score", -999) > -900],
                        key=lambda x: float(x.get("cv_score", -999)),
                        reverse=True,
                    )
                    top_names = [m["name"] for m in ranked[:3]]
                    if len(top_names) >= 2:
                        ens = train_voting_ensemble(top_names, df, features, target, problem_type)
                        if ens is not None and ens.get("cv_score", -999) > float(best_m.get("cv_score", -999)):
                            trained_models.append(ens)
                            retrain_notes.append(
                                f"AutoML Ensemble ({' + '.join(top_names)}) improved CV score to {ens['cv_score']:.3f} ({ens['status']})."
                            )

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
        df = pd.DataFrame([req.features])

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

    preds = pipeline.predict(scored_df[features])
    scored_df["predicted_output"] = preds
    if hasattr(pipeline, "predict_proba"):
        try:
            probs = pipeline.predict_proba(scored_df[features])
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
