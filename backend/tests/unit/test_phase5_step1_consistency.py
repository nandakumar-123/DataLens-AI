import io
import json
import os
import subprocess
import sys
import zipfile
import joblib
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.config.config import settings
from app.database.database import Base, get_db
from app.main import app
from app.models.dataset import AnalysisSession
from app.tools.automl import (
    build_preprocessor,
    decode_predictions,
    improve_single_model,
    train_supervised,
    train_voting_ensemble,
)


def _make_deterministic_dataset(n: int = 60, regression: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    cats = ["Alpha"] * 12 + ["Beta"] * 8 + [f"Cat_{i % 10}" for i in range(n - 20)]
    dates = pd.date_range("2025-01-01", periods=n, freq="D").strftime("%Y-%m-%d").tolist()
    num1 = rng.normal(100.0, 20.0, n).round(2)
    num2 = rng.uniform(10.0, 50.0, n).round(2)
    # Inject missing values
    num1[3] = np.nan
    cats[5] = None

    if regression:
        target = (0.5 * np.nan_to_num(num1, nan=100.0) + 1.2 * num2).round(2)
    else:
        target = np.where(np.nan_to_num(num1, nan=100.0) + num2 > 130.0, "Positive", "Negative")

    return pd.DataFrame({
        "signup_date": dates,
        "category": cats,
        "num1": num1,
        "num2": num2,
        "target": target,
    })


def test_1_to_4_frequency_date_unseen_and_missing_in_pipeline(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = _make_deterministic_dataset(n=60, regression=False)
    features = ["signup_date", "category", "num1", "num2"]

    base_res = train_supervised("Logistic Regression", df, features, "target", "classification")
    imp_res = improve_single_model("Logistic Regression", df, features, "target", "classification")
    ens_res = train_voting_ensemble(["Logistic Regression", "Decision Tree"], df, features, "target", "classification")
    assert ens_res is not None

    for res in (base_res, imp_res, ens_res):
        pipe = joblib.load(res["path"])
        assert "feature_engineer" in pipe.named_steps
        fe = pipe.named_steps["feature_engineer"]
        assert "category" in fe.freq_maps_
        assert "signup_date" in fe.date_cols_

        # Known category 'Alpha' must NOT get _freq = 0.0 during single-row inference
        known_row = pd.DataFrame([{"signup_date": "2025-02-10", "category": "Alpha", "num1": 110.0, "num2": 30.0}])
        fe_known = fe.transform(known_row)
        assert float(fe_known["category_freq"].iloc[0]) > 0.15
        assert int(fe_known["signup_date_year"].iloc[0]) == 2025

        # Unseen category & missing values must be handled safely without crashing
        unseen_row = pd.DataFrame([{"signup_date": None, "category": "BrandNewUnseen", "num1": np.nan, "num2": 25.0}])
        fe_unseen = fe.transform(unseen_row)
        assert float(fe_unseen["category_freq"].iloc[0]) == 0.0
        assert int(fe_unseen["signup_date_year"].iloc[0]) == 0
        assert len(pipe.predict(unseen_row)) == 1


def test_5_to_8_single_batch_zip_and_label_consistency(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

    db_path = tmp_path / "p5_s1.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    try:
        # Classification end-to-end
        df_cls = _make_deterministic_dataset(n=50, regression=False)
        csv_cls = tmp_path / "uploads" / "cls.csv"
        df_cls.to_csv(csv_cls, index=False)

        db = TestingSessionLocal()
        try:
            db.add(AnalysisSession(
                id="p5-s1-cls",
                status="agent_6_completed",
                combined_dataset_path=str(csv_cls),
                agent2_state_json=json.dumps({"current_path": str(csv_cls)}),
                agent6_state_json=json.dumps({
                    "learning_type": "supervised",
                    "target": "target",
                    "raw_features": ["signup_date", "category", "num1", "num2"],
                    "engineered_features": [],
                    "engineered_operation_ids": [],
                    "features": ["signup_date", "category", "num1", "num2"],
                }),
            ))
            db.commit()
        finally:
            db.close()

        assert client.get("/api/analysis/p5-s1-cls/agent-7/recommend").status_code == 200
        trn = client.post("/api/analysis/p5-s1-cls/agent-7/train", json={"models": ["Logistic Regression"]})
        assert trn.status_code == 200, trn.text
        model_id = trn.json()["best_model"]["model_id"]

        row1 = {"signup_date": "2025-02-15", "category": "Alpha", "num1": 125.0, "num2": 40.0}
        row2 = {"signup_date": "2025-02-16", "category": "UnseenCat", "num1": 70.0, "num2": 15.0}

        s_res = client.post(f"/api/analysis/p5-s1-cls/agent-7/predict/{model_id}", json={"features": row1})
        assert s_res.status_code == 200
        single_pred = s_res.json()["prediction"]
        assert single_pred in {"Positive", "Negative"}

        batch_df = pd.DataFrame([row1, row2])
        b_res = client.post(
            f"/api/analysis/p5-s1-cls/agent-7/predict-batch/{model_id}",
            files={"file": ("b.csv", batch_df.to_csv(index=False).encode("utf-8"), "text/csv")},
        )
        assert b_res.status_code == 200
        batch_preds = [r["predicted_output"] for r in b_res.json()["preview"]]
        assert batch_preds[0] == single_pred

        zip_res = client.get(f"/api/analysis/p5-s1-cls/agent-7/bundle/{model_id}")
        assert zip_res.status_code == 200
        bdir = tmp_path / "zip_cls"
        bdir.mkdir()
        with zipfile.ZipFile(io.BytesIO(zip_res.content), "r") as zf:
            zf.extractall(bdir)
        batch_df.to_csv(bdir / "in.csv", index=False)
        clean_env = {k: v for k, v in os.environ.items() if k.upper() != "PYTHONPATH"}
        proc = subprocess.run([sys.executable, "predict.py", "in.csv"], cwd=str(bdir), env=clean_env, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        zip_preds = [r["prediction"] for r in json.loads(proc.stdout)]
        assert zip_preds == batch_preds

        # Regression consistency
        df_reg = _make_deterministic_dataset(n=50, regression=True)
        csv_reg = tmp_path / "uploads" / "reg.csv"
        df_reg.to_csv(csv_reg, index=False)
        db = TestingSessionLocal()
        try:
            db.add(AnalysisSession(
                id="p5-s1-reg",
                status="agent_6_completed",
                combined_dataset_path=str(csv_reg),
                agent2_state_json=json.dumps({"current_path": str(csv_reg)}),
                agent6_state_json=json.dumps({
                    "learning_type": "supervised",
                    "target": "target",
                    "raw_features": ["signup_date", "category", "num1", "num2"],
                    "engineered_features": [],
                    "engineered_operation_ids": [],
                    "features": ["signup_date", "category", "num1", "num2"],
                }),
            ))
            db.commit()
        finally:
            db.close()

        assert client.get("/api/analysis/p5-s1-reg/agent-7/recommend").status_code == 200
        trn_r = client.post("/api/analysis/p5-s1-reg/agent-7/train", json={"models": ["Ridge"]})
        assert trn_r.status_code == 200
        rmid = trn_r.json()["best_model"]["model_id"]
        sr = client.post(f"/api/analysis/p5-s1-reg/agent-7/predict/{rmid}", json={"features": row1}).json()["prediction"]
        br = client.post(
            f"/api/analysis/p5-s1-reg/agent-7/predict-batch/{rmid}",
            files={"file": ("rb.csv", pd.DataFrame([row1]).to_csv(index=False).encode("utf-8"), "text/csv")},
        ).json()["preview"][0]["predicted_output"]
        assert abs(float(sr) - float(br)) < 1e-6
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_9_legacy_model_backward_compatibility(tmp_path):
    df = pd.DataFrame({
        "num1": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0],
        "cat": ["A", "B", "A", "B", "A", "B"],
        "y": [0, 1, 0, 1, 0, 1],
    })
    prep = build_preprocessor(df, ["num1", "cat"])
    legacy_pipe = Pipeline([("preprocessor", prep), ("model", LogisticRegression())])
    legacy_pipe.fit(df[["num1", "cat"]], df["y"])
    pkl_path = tmp_path / "legacy.pkl"
    joblib.dump(legacy_pipe, pkl_path)

    loaded = joblib.load(pkl_path)
    preds = decode_predictions(loaded, loaded.predict(df[["num1", "cat"]].head(2)))
    assert len(preds) == 2
    assert all(p in (0, 1) for p in preds)
