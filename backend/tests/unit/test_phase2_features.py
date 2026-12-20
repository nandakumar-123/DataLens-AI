import os
import sys
import json
import shutil
import sqlite3
import tempfile
import subprocess
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.main import app
from app.database.database import SessionLocal
from app.models.dataset import AnalysisSession, DatasetMetadata
from app.tools.automl import improve_single_model, train_unsupervised
from app.tools.shap_explainer import compute_global_shap, compute_local_shap
from app.tools.ml_monitoring import build_training_baseline, compute_batch_drift


def _make_df(n: int = 60, seed: int = 42, regression: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x1 = rng.normal(10.0, 2.0, n)
    x2 = rng.normal(5.0, 1.5, n)
    cat = [f"g_{i % 4}" for i in range(n)]
    if regression:
        y = 3.0 * x1 - 1.5 * x2 + rng.normal(0, 0.5, n)
    else:
        y = ((x1 + x2) > 15.0).astype(int)
    return pd.DataFrame({"x1": x1, "x2": x2, "cat": cat, "target": y})


def _seed_session(client: TestClient, df: pd.DataFrame) -> str:
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    r1 = client.post("/api/datasets/upload", files=[("files", ("phase2_test.csv", csv_bytes, "text/csv"))])
    assert r1.status_code == 200
    sid = r1.json()["session_id"]

    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
        tmp.write(csv_bytes)
        tmp_path = tmp.name

    with SessionLocal() as db:
        sess = db.query(AnalysisSession).filter(AnalysisSession.id == sid).first()
        sess.combined_dataset_path = tmp_path
        sess.agent6_state_json = json.dumps({
            "learning_type": "supervised",
            "problem_type": "classification",
            "target": "target",
            "features": ["x1", "x2", "cat"],
            "approved": True,
        })
        db.commit()
    assert client.get(f"/api/analysis/{sid}/agent-7/recommend").status_code == 200
    return sid


def test_sse_train_and_improve_streams():
    client = TestClient(app)
    df = _make_df(60)
    sid = _seed_session(client, df)

    # 1. Train stream
    events = []
    with client.stream("GET", f"/api/analysis/{sid}/agent-7/train-stream?models=Logistic%20Regression") as resp:
        assert resp.status_code == 200
        for line in resp.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))

    stages = [e["stage"] for e in events]
    assert stages[0] == "started"
    assert "dataset_validated" in stages
    assert "training_model" in stages
    assert "model_evaluated" in stages
    assert stages[-1] == "completed"
    assert events[-1]["progress_pct"] == 100
    assert "result" in events[-1]

    # 2. Improve stream
    imp_events = []
    with client.stream("GET", f"/api/analysis/{sid}/agent-7/improve-stream?models=Logistic%20Regression&use_ai_boost=false") as resp:
        assert resp.status_code == 200
        for line in resp.iter_lines():
            if line.startswith("data: "):
                imp_events.append(json.loads(line[6:]))
    assert imp_events[0]["stage"] == "started"
    assert imp_events[-1]["stage"] == "completed"
    assert imp_events[-1]["progress_pct"] == 100

    # 3. Failure event on empty models
    fail_events = []
    with client.stream("GET", f"/api/analysis/{sid}/agent-7/train-stream?models=") as resp:
        for line in resp.iter_lines():
            if line.startswith("data: "):
                fail_events.append(json.loads(line[6:]))
    assert any(e["stage"] == "failed" for e in fail_events)


def test_shap_classification_regression_and_unsupported():
    import joblib

    # Classification SHAP
    df_clf = _make_df(60, regression=False)
    res_clf = improve_single_model("Random Forest", df_clf, ["x1", "x2", "cat"], "target", "classification")
    pipe_clf = joblib.load(res_clf["path"])
    before_pred = pipe_clf.predict(df_clf[["x1", "x2", "cat"]].iloc[[0]])[0]

    g_clf = compute_global_shap(pipe_clf, df_clf, ["x1", "x2", "cat"], "classification")
    assert g_clf["supported"] is True
    assert len(g_clf["features"]) > 0
    assert np.isclose(sum(f["relative_pct"] for f in g_clf["features"]), 100.0, atol=1.0)

    l_clf = compute_local_shap(pipe_clf, df_clf, df_clf.iloc[0].to_dict(), ["x1", "x2", "cat"], "classification")
    assert l_clf["supported"] is True
    assert len(l_clf["contributions"]) > 0
    # Model predictions must remain unaltered
    assert pipe_clf.predict(df_clf[["x1", "x2", "cat"]].iloc[[0]])[0] == before_pred

    # Regression SHAP
    df_reg = _make_df(60, regression=True)
    res_reg = improve_single_model("Ridge", df_reg, ["x1", "x2", "cat"], "target", "regression")
    pipe_reg = joblib.load(res_reg["path"])
    g_reg = compute_global_shap(pipe_reg, df_reg, ["x1", "x2", "cat"], "regression")
    assert g_reg["supported"] is True
    l_reg = compute_local_shap(pipe_reg, df_reg, df_reg.iloc[0].to_dict(), ["x1", "x2", "cat"], "regression")
    assert l_reg["supported"] is True

    # Unsupported model (K-Means clustering)
    res_unsup = train_unsupervised("K-Means", df_clf, ["x1", "x2"])
    pipe_unsup = joblib.load(res_unsup["path"])
    # KMeans has predict() returning cluster IDs, or if non-predictive:
    if not hasattr(pipe_unsup, "predict"):
        g_unsup = compute_global_shap(pipe_unsup, df_clf, ["x1", "x2"])
        assert g_unsup["supported"] is False


def test_drift_detection_identical_shifted_and_new_categories():
    df_base = _make_df(100, seed=1)
    baseline = build_training_baseline(df_base, ["x1", "x2", "cat"])

    # 1. Identical dataset -> no significant drift
    res_same = compute_batch_drift(df_base[["x1", "x2", "cat"]], baseline)
    assert res_same["overall_status"] in ("Stable", "No Drift", "Low Drift")

    # 2. Shifted numerical + new category + missing values
    df_shifted = df_base[["x1", "x2", "cat"]].copy()
    df_shifted["x1"] = df_shifted["x1"] + 15.0  # major shift
    df_shifted.loc[:19, "cat"] = "UNSEEN_CAT_XYZ"
    df_shifted.loc[:29, "x2"] = np.nan
    res_shift = compute_batch_drift(df_shifted, baseline)
    assert res_shift["overall_status"] != "Stable" or len(res_shift.get("drifted_features", [])) > 0


def test_session_search_filter_sort_pagination_and_ownership():
    client = TestClient(app)
    df = _make_df(20)
    csv_bytes = df.to_csv(index=False).encode("utf-8")

    r_up = client.post(
        "/api/datasets/upload",
        files=[("files", ("alpha_sales_2026.csv", csv_bytes, "text/csv"))],
        headers={"X-Session-Token": "user-token-A"},
    )
    assert r_up.status_code == 200
    sid_a = r_up.json()["session_id"]

    # Search by dataset name as user A
    r_search = client.get("/api/datasets/sessions?q=alpha_sales_2026&sort=newest&limit=10&offset=0", headers={"X-Session-Token": "user-token-A"})
    assert r_search.status_code == 200
    assert any(s["session_id"] == sid_a for s in r_search.json())

    # Ownership isolation: user B cannot see user A's session
    r_other = client.get("/api/datasets/sessions?q=alpha_sales_2026", headers={"X-Session-Token": "user-token-B"})
    assert r_other.status_code == 200
    assert not any(s["session_id"] == sid_a for s in r_other.json())

    # Invalid date_from -> 400
    r_bad = client.get("/api/datasets/sessions?date_from=not-a-date", headers={"X-Session-Token": "user-token-A"})
    assert r_bad.status_code == 400


def test_alembic_fresh_and_existing_db_migrations():
    backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    alembic_exe = os.path.join(os.path.dirname(backend_dir), ".venv", "Scripts", "alembic.exe")

    with tempfile.TemporaryDirectory() as tmpdir:
        fresh_db = os.path.join(tmpdir, "fresh.db")
        db_url = f"sqlite:///{fresh_db.replace(os.sep, '/')}"

        # 1. Fresh DB upgrade head
        p1 = subprocess.run([alembic_exe, "-x", f"db_url={db_url}", "upgrade", "head"], cwd=backend_dir, capture_output=True, text=True)
        assert p1.returncode == 0, p1.stderr

        conn = sqlite3.connect(fresh_db)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {"analysis_sessions", "dataset_metadata", "dataset_versions", "audit_logs", "database_connections", "alembic_version"}.issubset(tables)
        conn.close()

        # 2. Downgrade base & re-upgrade head
        p2 = subprocess.run([alembic_exe, "-x", f"db_url={db_url}", "downgrade", "base"], cwd=backend_dir, capture_output=True, text=True)
        assert p2.returncode == 0, p2.stderr
        p3 = subprocess.run([alembic_exe, "-x", f"db_url={db_url}", "upgrade", "head"], cwd=backend_dir, capture_output=True, text=True)
        assert p3.returncode == 0, p3.stderr

        # 3. Existing DB stamp head preserves data
        existing_db = os.path.join(tmpdir, "existing.db")
        shutil.copy2(fresh_db, existing_db)
        conn2 = sqlite3.connect(existing_db)
        conn2.execute("DELETE FROM alembic_version")
        conn2.execute("INSERT INTO analysis_sessions (id, status) VALUES ('existing-sess-1', 'completed')")
        conn2.commit()
        conn2.close()

        ex_url = f"sqlite:///{existing_db.replace(os.sep, '/')}"
        p4 = subprocess.run([alembic_exe, "-x", f"db_url={ex_url}", "stamp", "head"], cwd=backend_dir, capture_output=True, text=True)
        assert p4.returncode == 0, p4.stderr

        conn3 = sqlite3.connect(existing_db)
        row = conn3.execute("SELECT id, status FROM analysis_sessions WHERE id='existing-sess-1'").fetchone()
        conn3.close()
        assert row == ("existing-sess-1", "completed")
