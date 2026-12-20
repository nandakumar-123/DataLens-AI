import json
import os
import sqlite3
import sys
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.config.config import settings
from app.database.database import Base, engine as prod_engine, get_db
from app.main import app
from app.models.dataset import AnalysisSession


def test_sqlite_engine_pool_configuration():
    assert prod_engine.pool.size() == 5
    assert prod_engine.pool._max_overflow == 10


def test_agent6_engineering_then_agent7_raw_prediction_and_legacy_fallback(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

    db_path = tmp_path / "p5_s2.db"
    test_engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    try:
        rng = np.random.default_rng(42)
        n = 36
        df = pd.DataFrame({
            "signup_date": pd.date_range("2025-01-01", periods=n, freq="D").strftime("%Y-%m-%d").tolist(),
            "income": rng.uniform(1000, 50000, n).round(2),
            "city": [f"city_{i % 6}" for i in range(n)],
            "target": np.where(np.arange(n) % 2 == 0, "Yes", "No"),
        })
        csv_path = tmp_path / "uploads" / "p5s2.csv"
        df.to_csv(csv_path, index=False)

        db = TestingSessionLocal()
        try:
            db.add(AnalysisSession(
                id="p5-s2-eng",
                status="agent_6_completed",
                combined_dataset_path=str(csv_path),
                agent2_state_json=json.dumps({"current_path": str(csv_path)}),
                agent6_state_json=json.dumps({
                    "learning_type": "supervised",
                    "target": "target",
                    "raw_features": ["signup_date", "income", "city"],
                    "engineered_features": [],
                    "engineered_operation_ids": [],
                    "features": ["signup_date", "income", "city"],
                }),
            ))
            db.commit()
        finally:
            db.close()

        assert client.post("/api/analysis/p5-s2-eng/agent-6/engineer", json={"operation_ids": ["log1p::income"]}).status_code == 200
        rec = client.get("/api/analysis/p5-s2-eng/agent-7/recommend").json()
        assert rec["raw_features"] == ["signup_date", "income", "city"]

        trn = client.post("/api/analysis/p5-s2-eng/agent-7/train", json={"models": ["Logistic Regression"]})
        assert trn.status_code == 200
        model_id = trn.json()["best_model"]["model_id"]

        # Predict using RAW features only
        pred_res = client.post(
            f"/api/analysis/p5-s2-eng/agent-7/predict/{model_id}",
            json={"features": {"signup_date": "2025-02-01", "income": 30000.0, "city": "city_1"}},
        )
        assert pred_res.status_code == 200
        assert pred_res.json()["prediction"] in {"Yes", "No"}

        # Missing raw feature validation in batch endpoint
        bad_batch = pd.DataFrame([{"income": 30000.0, "city": "city_1"}])
        bad_res = client.post(
            f"/api/analysis/p5-s2-eng/agent-7/predict-batch/{model_id}",
            files={"file": ("bad.csv", bad_batch.to_csv(index=False).encode("utf-8"), "text/csv")},
        )
        assert bad_res.status_code == 400
        assert "missing required" in bad_res.json()["detail"].lower()

        # Legacy session without raw_features
        db = TestingSessionLocal()
        try:
            db.add(AnalysisSession(
                id="p5-s2-legacy",
                status="agent_6_completed",
                combined_dataset_path=str(csv_path),
                agent6_state_json=json.dumps({
                    "learning_type": "supervised",
                    "target": "target",
                    "features": ["signup_date", "income", "city"],
                }),
            ))
            db.commit()
        finally:
            db.close()
        leg_rec = client.get("/api/analysis/p5-s2-legacy/agent-7/recommend").json()
        assert leg_rec["raw_features"] == ["signup_date", "income", "city"]
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_datalens_db_untouched():
    db_file = os.path.join(BACKEND_DIR, "datalens.db")
    conn = sqlite3.connect(db_file)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT COUNT(*) FROM analysis_sessions").fetchone()[0] >= 776
    finally:
        conn.close()
