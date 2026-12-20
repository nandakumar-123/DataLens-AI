import io
import os
import sys
import json
import zipfile
import tempfile
import importlib.util
import joblib
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.tools.automl import (
    DataLensFeatureEngineer,
    build_dynamic_preprocessor,
    improve_single_model,
    ai_interrupt_and_optimize,
)


def _make_synthetic_df(n: int = 120, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    cats = [f"cat_{i % 12}" for i in range(n)]  # 12 categories -> triggers frequency encoding (>8)
    dates = pd.date_range("2025-01-01", periods=n, freq="D").strftime("%Y-%m-%d").tolist()
    x1 = rng.normal(10.0, 3.0, n)
    x2 = rng.normal(5.0, 2.0, n)
    y = ((x1 ** 2 + x2) > 110).astype(int)
    return pd.DataFrame({
        "x1": x1,
        "x2": x2,
        "category": cats,
        "order_date": dates,
        "target": y,
    })


def test_1_pipeline_feature_engineering():
    df = _make_synthetic_df(80)
    features = ["x1", "x2", "category", "order_date"]
    fe = DataLensFeatureEngineer(enable_engineering=True, high_card_threshold=8)
    transformed = fe.fit_transform(df[features])

    assert "order_date_year" in transformed.columns
    assert "order_date_month" in transformed.columns
    assert "order_date_dow" in transformed.columns
    assert "category_freq" in transformed.columns
    assert "category_len" in transformed.columns
    assert "x1_sq" in transformed.columns
    assert "x1_x_x2" in transformed.columns
    assert "x1_div_x2" in transformed.columns
    assert list(transformed.columns) == list(fe.get_feature_names_out())


def test_2_frequency_mapping_persistence_and_unseen_fallback():
    df = _make_synthetic_df(100)
    fe = DataLensFeatureEngineer(enable_engineering=True, high_card_threshold=8)
    fe.fit(df[["x1", "x2", "category", "order_date"]])

    stored_map = dict(fe.freq_maps_["category"])
    assert len(stored_map) == 12
    assert np.isclose(sum(stored_map.values()), 1.0, atol=1e-6)

    # Unseen category must receive 0.0 fallback and must NOT mutate stored_map
    unseen_df = pd.DataFrame([{
        "x1": 10.0,
        "x2": 5.0,
        "category": "NEVER_SEEN_CATEGORY",
        "order_date": "2025-06-01",
    }])
    out = fe.transform(unseen_df)
    assert float(out["category_freq"].iloc[0]) == 0.0
    assert fe.freq_maps_["category"] == stored_map

    # Surviving joblib serialization/deserialization
    with tempfile.NamedTemporaryFile(suffix=".pkl", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        joblib.dump(fe, tmp_path)
        fe_loaded = joblib.load(tmp_path)
        out_loaded = fe_loaded.transform(unseen_df)
        assert float(out_loaded["category_freq"].iloc[0]) == 0.0
        assert fe_loaded.freq_maps_["category"] == stored_map
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def test_3_4_5_6_single_batch_consistency_and_pkl_reload():
    df = _make_synthetic_df(120)
    features = ["x1", "x2", "category", "order_date"]
    res = improve_single_model("Logistic Regression", df, features, "target", "classification")
    model_path = res["path"]
    assert os.path.exists(model_path)

    pipe = joblib.load(model_path)
    assert "feature_engineer" in pipe.named_steps

    test_rows = df[features].iloc[:5].copy()
    # Test 3 & 4: Single vs Batch
    single_row = test_rows.iloc[[2]]
    single_pred = pipe.predict(single_row)[0]
    single_prob = pipe.predict_proba(single_row)[0]

    batch_preds = pipe.predict(test_rows)
    batch_probs = pipe.predict_proba(test_rows)
    assert len(batch_preds) == len(test_rows)

    # Test 5: Single-row vs Batch row 2 consistency
    assert single_pred == batch_preds[2]
    assert np.allclose(single_prob, batch_probs[2], atol=1e-7)

    # Test 6: Reloaded .pkl prediction consistency
    with tempfile.NamedTemporaryFile(suffix=".pkl", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        joblib.dump(pipe, tmp_path)
        reloaded = joblib.load(tmp_path)
        assert reloaded.predict(single_row)[0] == single_pred
        assert np.allclose(reloaded.predict_proba(single_row)[0], single_prob, atol=1e-7)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def test_7_zip_export_and_reload_prediction():
    client = TestClient(app)
    df = _make_synthetic_df(80)
    csv_bytes = df.to_csv(index=False).encode("utf-8")

    # Start session via /api/datasets/upload
    r1 = client.post(
        "/api/datasets/upload",
        files=[("files", ("synthetic.csv", csv_bytes, "text/csv"))],
    )
    assert r1.status_code == 200
    session_id = r1.json()["session_id"]

    # Seed combined_dataset_path and Agent 6 state in DB for Agent 7 API test
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp_csv:
        tmp_csv.write(csv_bytes)
        tmp_csv_path = tmp_csv.name

    from app.database.database import SessionLocal
    from app.models.dataset import AnalysisSession
    with SessionLocal() as db:
        sess = db.query(AnalysisSession).filter(AnalysisSession.id == session_id).first()
        sess.combined_dataset_path = tmp_csv_path
        sess.agent6_state_json = json.dumps({
            "learning_type": "supervised",
            "problem_type": "classification",
            "target": "target",
            "features": ["x1", "x2", "category", "order_date"],
            "approved": True,
        })
        db.commit()
    r7_rec = client.get(f"/api/analysis/{session_id}/agent-7/recommend")
    assert r7_rec.status_code == 200, r7_rec.text

    r7_train = client.post(
        f"/api/analysis/{session_id}/agent-7/train",
        json={"models": ["Logistic Regression"]},
    )
    assert r7_train.status_code == 200

    r7_imp = client.post(
        f"/api/analysis/{session_id}/agent-7/improve",
        json={"models": ["Logistic Regression"], "use_ai_boost": False},
    )
    assert r7_imp.status_code == 200
    imp_data = r7_imp.json()
    model_id = imp_data["trained_models"][0]["model_id"]

    # Single API prediction
    sample_payload = {
        "x1": float(df["x1"].iloc[0]),
        "x2": float(df["x2"].iloc[0]),
        "category": str(df["category"].iloc[0]),
        "order_date": str(df["order_date"].iloc[0]),
    }
    r_pred = client.post(
        f"/api/analysis/{session_id}/agent-7/predict/{model_id}",
        json={"features": sample_payload},
    )
    assert r_pred.status_code == 200
    api_pred = r_pred.json()["prediction"]

    # Batch API prediction
    batch_csv = df[["x1", "x2", "category", "order_date"]].iloc[:5].to_csv(index=False).encode("utf-8")
    r_batch = client.post(
        f"/api/analysis/{session_id}/agent-7/predict-batch/{model_id}",
        files={"file": ("batch.csv", batch_csv, "text/csv")},
    )
    assert r_batch.status_code == 200
    batch_preview = r_batch.json()["preview"]
    assert len(batch_preview) == 5
    assert batch_preview[0]["predicted_output"] == api_pred

    # Download ZIP bundle and execute predict.py standalone
    r_zip = client.get(f"/api/analysis/{session_id}/agent-7/bundle/{model_id}")
    assert r_zip.status_code == 200

    with tempfile.TemporaryDirectory() as tmpdir:
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            zf.extractall(tmpdir)
        assert os.path.exists(os.path.join(tmpdir, "model.joblib"))
        assert os.path.exists(os.path.join(tmpdir, "predict.py"))

        # Verify standalone execution in a clean Python subprocess with NO backend on PYTHONPATH
        import subprocess
        sample_csv_path = os.path.join(tmpdir, "input.csv")
        pd.DataFrame([sample_payload]).to_csv(sample_csv_path, index=False)
        clean_env = {k: v for k, v in os.environ.items() if k.upper() != "PYTHONPATH"}
        proc = subprocess.run(
            [sys.executable, "predict.py", "input.csv"],
            cwd=tmpdir,
            env=clean_env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, f"predict.py failed: {proc.stderr}"
        zip_out = json.loads(proc.stdout)
        assert zip_out[0]["prediction"] == api_pred


def test_8_improve_single_model_pipeline_and_predict():
    df = _make_synthetic_df(120)
    features = ["x1", "x2", "category", "order_date"]
    res = improve_single_model("Random Forest", df, features, "target", "classification")
    pipe = joblib.load(res["path"])
    assert "feature_engineer" in pipe.named_steps
    preds = pipe.predict(df[features].iloc[:3])
    assert len(preds) == 3


def test_9_ai_interrupt_and_optimize_pipeline():
    df = _make_synthetic_df(120)
    features = ["x1", "x2", "category", "order_date"]
    res = ai_interrupt_and_optimize(df, features, "target", "classification", current_best_cv=0.65)
    assert res is not None
    pipe = joblib.load(res["path"])
    assert "feature_engineer" in pipe.named_steps
    preds = pipe.predict(df[features].iloc[:4])
    assert len(preds) == 4


def test_10_data_leakage_isolation():
    train_df = pd.DataFrame({
        "x1": [1.0, 2.0, 3.0, 4.0, 5.0] * 4,
        "x2": [2.0, 4.0, 6.0, 8.0, 10.0] * 4,
        "category": [f"train_cat_{i % 10}" for i in range(20)],
        "target": [0, 1, 0, 1, 0] * 4,
    })
    val_df = pd.DataFrame({
        "x1": [1000.0, 2000.0],
        "x2": [5000.0, 6000.0],
        "category": ["VAL_ONLY_CAT", "VAL_ONLY_CAT"],
        "target": [1, 0],
    })

    fe = DataLensFeatureEngineer(enable_engineering=True, high_card_threshold=8)
    fe.fit(train_df[["x1", "x2", "category"]])

    # Validation category must not appear in learned freq_maps_, and must map to 0.0
    assert "VAL_ONLY_CAT" not in fe.freq_maps_["category"]
    # Validation extreme values (1000, 5000) must not alter training clip_bounds_
    assert fe.clip_bounds_["x1"][1] <= 5.0
    # Target column must not be in input_features_ or feature_names_out_
    assert "target" not in fe.input_features_
    assert "target" not in fe.feature_names_out_

    val_out = fe.transform(val_df[["x1", "x2", "category"]])
    assert float(val_out["category_freq"].iloc[0]) == 0.0
    assert float(val_out["x1"].iloc[0]) <= 5.0


def test_11_non_grid_models_use_complete_pipeline():
    df = _make_synthetic_df(120)
    features = ["x1", "x2", "category", "order_date"]

    # Classification models without param_grids
    for model_name in ("Naive Bayes", "Quadratic Discriminant Analysis"):
        res = improve_single_model(model_name, df, features, "target", "classification")
        pipe = joblib.load(res["path"])
        assert "feature_engineer" in pipe.named_steps, f"{model_name} missing feature_engineer: {res.get('improvement_notes')}"
        single_pred = pipe.predict(df[features].iloc[[0]])[0]
        batch_preds = pipe.predict(df[features].iloc[:4])
        assert len(batch_preds) == 4
        assert single_pred == batch_preds[0]

    # Regression model without param_grid
    df_reg = df.copy()
    df_reg["reg_target"] = df_reg["x1"] * 2.5 + df_reg["x2"]
    res_reg = improve_single_model("Linear Regression", df_reg, features, "reg_target", "regression")
    pipe_reg = joblib.load(res_reg["path"])
    assert "feature_engineer" in pipe_reg.named_steps
    single_reg = pipe_reg.predict(df_reg[features].iloc[[0]])[0]
    batch_reg = pipe_reg.predict(df_reg[features].iloc[:4])
    assert len(batch_reg) == 4
    assert np.isclose(single_reg, batch_reg[0], atol=1e-7)
