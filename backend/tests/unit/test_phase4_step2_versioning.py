import io
import json
import os
import subprocess
import sys
import zipfile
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
from app.models.dataset import AnalysisSession, DatasetVersion
from app.tools.audit import compute_file_sha256, record_dataset_version


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

    db_path = tmp_path / "test_step2.db"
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


def _create_session_with_csv(SessionLocal, tmp_path, df: pd.DataFrame, session_id: str, learning_type: str = "supervised"):
    orig_path = tmp_path / "uploads" / f"orig_{session_id}.csv"
    df.to_csv(orig_path, index=False)
    orig_hash = compute_file_sha256(str(orig_path))

    db = SessionLocal()
    try:
        sess = AnalysisSession(
            id=session_id,
            status="agent_6_completed",
            combined_dataset_path=str(orig_path),
            agent2_state_json=json.dumps({"current_path": str(orig_path)}),
            agent6_state_json=json.dumps({
                "learning_type": learning_type,
                "target": "target",
                "raw_features": ["signup_date", "income", "city"],
                "engineered_features": [],
                "engineered_operation_ids": [],
                "features": ["signup_date", "income", "city"],
            }),
        )
        db.add(sess)
        db.commit()
        v1 = record_dataset_version(db, session_id, str(orig_path), "initial_upload")
        return str(orig_path), orig_hash, v1
    finally:
        db.close()


def _make_sample_df(n: int = 36, regression: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    dates = pd.date_range("2025-01-01", periods=n, freq="D").strftime("%Y-%m-%d").tolist()
    income = rng.uniform(1000, 50000, n).round(2)
    cities = [f"city_{i % 10}" for i in range(n)]
    if regression:
        target = (0.01 * income + rng.normal(0, 5, n)).round(2)
    else:
        target = np.where(income > 25000, "HighValue", "Standard")
    return pd.DataFrame({
        "signup_date": dates,
        "income": income,
        "city": cities,
        "target": target,
    })


def test_1_to_6_versioning_sha256_and_feature_separation(isolated_env):
    client, SessionLocal, tmp_path = isolated_env
    df = _make_sample_df(n=36, regression=False)
    orig_path, orig_hash, _ = _create_session_with_csv(SessionLocal, tmp_path, df, "sess-step2-ver")

    res = client.post(
        "/api/analysis/sess-step2-ver/agent-6/engineer",
        json={"operation_ids": ["date_parts::signup_date", "log1p::income"]},
    )
    assert res.status_code == 200, res.text
    body = res.json()

    # 1. Original dataset is never overwritten & 5. Previous version unchanged
    assert compute_file_sha256(orig_path) == orig_hash

    # 2. Feature engineering creates a new versioned file
    new_path = body["dataset_path"]
    assert new_path != orig_path
    assert os.path.exists(new_path)

    # 3. DatasetVersion records the new file & 4. SHA-256 integrity succeeds
    db = SessionLocal()
    try:
        versions = db.query(DatasetVersion).filter(DatasetVersion.session_id == "sess-step2-ver").order_by(DatasetVersion.version_number.asc()).all()
        assert len(versions) == 2
        assert versions[0].file_path == orig_path
        assert versions[0].file_hash == orig_hash
        assert versions[1].file_path == new_path
        assert versions[1].file_hash == compute_file_sha256(new_path)
    finally:
        db.close()

    # 6. raw_features and engineered_features are stored separately
    assert body["raw_features"] == ["signup_date", "income", "city"]
    assert set(body["engineered_features"]) == {"signup_date_month", "signup_date_dayofweek", "income_log1p"}
    assert set(body["raw_features"]).isdisjoint(set(body["engineered_features"]))


def test_7_backward_compatibility_without_raw_features(isolated_env):
    client, SessionLocal, tmp_path = isolated_env
    df = _make_sample_df(n=30, regression=False)
    orig_path = tmp_path / "uploads" / "legacy.csv"
    df.to_csv(orig_path, index=False)

    db = SessionLocal()
    try:
        sess = AnalysisSession(
            id="sess-legacy",
            status="agent_6_completed",
            combined_dataset_path=str(orig_path),
            agent6_state_json=json.dumps({
                "learning_type": "supervised",
                "target": "target",
                "features": ["signup_date", "income", "city"],
            }),
        )
        db.add(sess)
        db.commit()
    finally:
        db.close()

    rec = client.get("/api/analysis/sess-legacy/agent-7/recommend")
    assert rec.status_code == 200, rec.text
    data = rec.json()
    assert data["raw_features"] == ["signup_date", "income", "city"]


def test_8_to_14_standalone_zip_classification_raw_inputs_and_consistency(isolated_env):
    client, SessionLocal, tmp_path = isolated_env
    df = _make_sample_df(n=40, regression=False)
    _create_session_with_csv(SessionLocal, tmp_path, df, "sess-zip-cls")

    eng = client.post(
        "/api/analysis/sess-zip-cls/agent-6/engineer",
        json={"operation_ids": ["date_parts::signup_date", "log1p::income"]},
    )
    assert eng.status_code == 200

    rec = client.get("/api/analysis/sess-zip-cls/agent-7/recommend")
    assert rec.status_code == 200

    trn = client.post(
        "/api/analysis/sess-zip-cls/agent-7/train",
        json={"models": ["Logistic Regression"]},
    )
    assert trn.status_code == 200, trn.text
    model_id = trn.json()["best_model"]["model_id"]

    # App single-row prediction using RAW features only
    raw_row = {"signup_date": "2025-03-15", "income": 42000.0, "city": "unseen_city_xyz"}
    single_res = client.post(
        f"/api/analysis/sess-zip-cls/agent-7/predict/{model_id}",
        json={"features": raw_row},
    )
    assert single_res.status_code == 200, single_res.text
    app_single = single_res.json()
    assert app_single["prediction"] in {"HighValue", "Standard"}

    # App batch prediction using RAW CSV columns only
    batch_df = pd.DataFrame([
        raw_row,
        {"signup_date": "2025-02-01", "income": 3000.0, "city": "city_1"},
    ])
    batch_res = client.post(
        f"/api/analysis/sess-zip-cls/agent-7/predict-batch/{model_id}",
        files={"file": ("raw_batch.csv", batch_df.to_csv(index=False).encode("utf-8"), "text/csv")},
    )
    assert batch_res.status_code == 200, batch_res.text
    app_batch_preds = [r["predicted_output"] for r in batch_res.json()["preview"]]
    assert app_batch_preds[0] == app_single["prediction"]

    # Download ZIP bundle and extract outside project
    zip_res = client.get(f"/api/analysis/sess-zip-cls/agent-7/bundle/{model_id}")
    assert zip_res.status_code == 200
    bundle_dir = tmp_path / "extracted_bundle"
    bundle_dir.mkdir()
    with zipfile.ZipFile(io.BytesIO(zip_res.content), "r") as zf:
        zf.extractall(bundle_dir)

    raw_csv = bundle_dir / "raw_input.csv"
    batch_df.to_csv(raw_csv, index=False)

    # 8. Run standalone predict.py in clean subprocess WITHOUT PYTHONPATH to backend
    clean_env = {k: v for k, v in os.environ.items() if k.upper() != "PYTHONPATH"}
    proc = subprocess.run(
        [sys.executable, "predict.py", "raw_input.csv"],
        cwd=str(bundle_dir),
        env=clean_env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    zip_preds = json.loads(proc.stdout)
    assert [r["prediction"] for r in zip_preds] == app_batch_preds
    assert zip_preds[0]["prediction"] == app_single["prediction"]

    # 10. Missing required raw columns produces a clear error
    bad_proc = subprocess.run(
        [sys.executable, "-c", "import predict; predict.predict_records([{'income': 100.0}])"],
        cwd=str(bundle_dir),
        env=clean_env,
        capture_output=True,
        text=True,
    )
    assert bad_proc.returncode != 0
    assert "Missing required raw features" in bad_proc.stderr


def test_15_regression_standalone_zip_prediction(isolated_env):
    client, SessionLocal, tmp_path = isolated_env
    df = _make_sample_df(n=40, regression=True)
    _create_session_with_csv(SessionLocal, tmp_path, df, "sess-zip-reg")

    client.post("/api/analysis/sess-zip-reg/agent-6/engineer", json={"operation_ids": ["log1p::income"]})
    client.get("/api/analysis/sess-zip-reg/agent-7/recommend")
    trn = client.post("/api/analysis/sess-zip-reg/agent-7/train", json={"models": ["Ridge"]})
    assert trn.status_code == 200, trn.text
    model_id = trn.json()["best_model"]["model_id"]

    raw_row = {"signup_date": "2025-04-01", "income": 25000.0, "city": "city_2"}
    app_pred = client.post(
        f"/api/analysis/sess-zip-reg/agent-7/predict/{model_id}",
        json={"features": raw_row},
    ).json()["prediction"]

    zip_res = client.get(f"/api/analysis/sess-zip-reg/agent-7/bundle/{model_id}")
    bundle_dir = tmp_path / "reg_bundle"
    bundle_dir.mkdir()
    with zipfile.ZipFile(io.BytesIO(zip_res.content), "r") as zf:
        zf.extractall(bundle_dir)

    pd.DataFrame([raw_row]).to_csv(bundle_dir / "reg_input.csv", index=False)
    clean_env = {k: v for k, v in os.environ.items() if k.upper() != "PYTHONPATH"}
    proc = subprocess.run(
        [sys.executable, "predict.py", "reg_input.csv"],
        cwd=str(bundle_dir),
        env=clean_env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    zip_pred = json.loads(proc.stdout)[0]["prediction"]
    assert abs(float(zip_pred) - float(app_pred)) < 1e-6
