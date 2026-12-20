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

from app.config.config import settings
from app.database.database import Base, get_db
from app.main import app
from app.models.dataset import AnalysisSession


@pytest.fixture()
def ind_env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

    db_path = tmp_path / "ind_test.db"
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


def test_sla_error_analysis_and_champion_promotion(ind_env):
    client, SessionLocal, tmp_path = ind_env
    rng = np.random.default_rng(7)
    n = 40
    price = rng.uniform(10, 100, n).round(2)
    qty = rng.integers(1, 10, n)
    target = np.where(price + 5 * qty > 80, "High", "Low")
    # Flip 2 labels intentionally so error analysis finds misclassified rows
    target[0] = "Low" if target[0] == "High" else "High"
    target[1] = "Low" if target[1] == "High" else "High"

    df = pd.DataFrame({"price": price, "qty": qty, "target": target})
    csv_path = tmp_path / "uploads" / "ind.csv"
    df.to_csv(csv_path, index=False)

    db = SessionLocal()
    try:
        db.add(AnalysisSession(
            id="ind-sess",
            status="agent_6_completed",
            combined_dataset_path=str(csv_path),
            agent2_state_json=json.dumps({"current_path": str(csv_path)}),
            agent6_state_json=json.dumps({
                "learning_type": "supervised",
                "target": "target",
                "raw_features": ["price", "qty"],
                "engineered_features": [],
                "engineered_operation_ids": [],
                "features": ["price", "qty"],
            }),
        ))
        db.commit()
    finally:
        db.close()

    # 1. Data Quality SLA Check
    sla_pass = client.post(
        "/api/analysis/ind-sess/agent-2/sla-check",
        json={"min_rows": 20, "max_missing_pct": 1.0, "max_duplicate_pct": 5.0, "non_negative_columns": ["price"]},
    )
    assert sla_pass.status_code == 200, sla_pass.text
    assert sla_pass.json()["passed"] is True

    sla_fail = client.post(
        "/api/analysis/ind-sess/agent-2/sla-check",
        json={"min_rows": 100, "max_missing_pct": 1.0, "max_duplicate_pct": 5.0, "non_negative_columns": []},
    )
    assert sla_fail.status_code == 200
    assert sla_fail.json()["passed"] is False

    # 2. Train 2 models (auto-records ExperimentRun rows)
    assert client.get("/api/analysis/ind-sess/agent-7/recommend").status_code == 200
    trn = client.post("/api/analysis/ind-sess/agent-7/train", json={"models": ["Logistic Regression", "Decision Tree"]})
    assert trn.status_code == 200, trn.text
    model_id = trn.json()["best_model"]["model_id"]

    # 3. Error Analysis Inspector
    ea = client.get(f"/api/analysis/ind-sess/agent-7/error-analysis/{model_id}?limit=10")
    assert ea.status_code == 200, ea.text
    ea_body = ea.json()
    assert ea_body["total_evaluated"] == n
    assert ea_body["problem_type"] == "classification"
    assert "items" in ea_body

    # 4. Champion / Challenger Promotion
    exps = client.get("/api/analysis/ind-sess/experiments").json()
    assert len(exps) == 2
    e1, e2 = exps[0]["experiment_id"], exps[1]["experiment_id"]

    p1 = client.post(f"/api/analysis/ind-sess/experiments/{e1}/promote", json={"stage": "champion"})
    assert p1.status_code == 200
    assert p1.json()["status"] == "champion"

    # Promoting e2 must automatically demote e1 to challenger
    p2 = client.post(f"/api/analysis/ind-sess/experiments/{e2}/promote", json={"stage": "champion"})
    assert p2.status_code == 200
    assert p2.json()["status"] == "champion"

    after = {r["experiment_id"]: r["status"] for r in client.get("/api/analysis/ind-sess/experiments").json()}
    assert after[e2] == "champion"
    assert after[e1] == "challenger"
