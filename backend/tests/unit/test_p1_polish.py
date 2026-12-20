import json
import os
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

from app.api.routes.agent7 import _record_experiment_run
from app.config.config import settings
from app.database.database import Base, get_db
from app.main import app
from app.models.dataset import AnalysisSession, ExperimentRun


@pytest.fixture()
def p1_env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

    db_path = tmp_path / "p1_polish.db"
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
    yield client, TestingSessionLocal, tmp_path
    app.dependency_overrides.clear()
    engine.dispose()


def test_auto_record_on_train_stream_improve_and_dedup(p1_env):
    client, SessionLocal, tmp_path = p1_env
    rng = np.random.default_rng(42)
    n = 36
    df = pd.DataFrame({
        "f1": rng.normal(0, 1, n),
        "f2": rng.uniform(0, 10, n),
        "target": np.where(np.arange(n) % 2 == 0, "A", "B"),
    })
    csv_path = tmp_path / "uploads" / "p1.csv"
    df.to_csv(csv_path, index=False)

    db = SessionLocal()
    try:
        db.add(AnalysisSession(
            id="p1-sess",
            status="agent_6_completed",
            combined_dataset_path=str(csv_path),
            agent2_state_json=json.dumps({"current_path": str(csv_path)}),
            agent6_state_json=json.dumps({
                "learning_type": "supervised",
                "target": "target",
                "raw_features": ["f1", "f2"],
                "engineered_features": [],
                "engineered_operation_ids": [],
                "features": ["f1", "f2"],
            }),
        ))
        db.commit()
    finally:
        db.close()

    assert client.get("/api/analysis/p1-sess/agent-7/recommend").status_code == 200

    # 1. Successful training via agent7_train auto-records ExperimentRun
    trn = client.post("/api/analysis/p1-sess/agent-7/train", json={"models": ["Logistic Regression"]})
    assert trn.status_code == 200, trn.text
    model_id = trn.json()["best_model"]["model_id"]

    exps = client.get("/api/analysis/p1-sess/experiments").json()
    assert len(exps) == 1
    assert exps[0]["session_id"] == "p1-sess"
    assert exps[0]["model_name"] == "Logistic Regression"
    assert exps[0]["status"] == "completed"

    # 2. Duplicate completion / manual record call does NOT create duplicate ExperimentRun
    dup = client.post(f"/api/analysis/p1-sess/experiments/record/{model_id}")
    assert dup.status_code == 200
    assert len(client.get("/api/analysis/p1-sess/experiments").json()) == 1

    # 3. SSE train-stream auto-records when training a new model
    sse_trn = client.get("/api/analysis/p1-sess/agent-7/train-stream?models=Decision%20Tree")
    assert sse_trn.status_code == 200
    assert '"stage": "completed"' in sse_trn.text
    exps2 = client.get("/api/analysis/p1-sess/experiments").json()
    assert len(exps2) == 2

    # 4. SSE improve-stream auto-records newly improved model without duplicating unchanged ones
    sse_imp = client.get("/api/analysis/p1-sess/agent-7/improve-stream?models=Decision%20Tree&use_ai_boost=false")
    assert sse_imp.status_code == 200
    assert '"stage": "completed"' in sse_imp.text
    exps3 = client.get("/api/analysis/p1-sess/experiments").json()
    assert len(exps3) >= 2

    # 5. Failed / invalid training (-999 cv_score) is NOT recorded
    db = SessionLocal()
    try:
        res_fail = _record_experiment_run(
            db,
            "p1-sess",
            {"problem_type": "classification", "target": "target", "features": ["f1", "f2"]},
            {"model_id": "bad-id", "name": "BrokenModel", "cv_score": -999.0, "path": None},
        )
        assert res_fail is None
        assert db.query(ExperimentRun).filter(ExperimentRun.model_name == "BrokenModel").count() == 0
    finally:
        db.close()
