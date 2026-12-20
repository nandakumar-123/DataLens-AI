import os
import json
import tempfile
import pandas as pd
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.tools.benchmarking import list_golden_datasets, run_golden_benchmark, load_benchmark_history
from app.tools.notebook_runner import execute_notebook_cell_isolated, get_notebook_security_policy


def test_benchmark_classification_and_regression_reproducibility():
    datasets = list_golden_datasets()
    assert {d["id"] for d in datasets} >= {"iris", "breast_cancer", "diabetes"}

    r1 = run_golden_benchmark("iris", algorithms=["Logistic Regression", "Random Forest"], cv_folds=3, random_seed=42)
    r2 = run_golden_benchmark("iris", algorithms=["Logistic Regression", "Random Forest"], cv_folds=3, random_seed=42)
    assert r1["dataset_hash"] == r2["dataset_hash"]
    assert r1["results"][0]["cv_mean"] == r2["results"][0]["cv_mean"]
    assert r1["results"][0]["metrics"]["accuracy"] >= 0.85

    r_reg = run_golden_benchmark("diabetes", algorithms=["Ridge"], cv_folds=3, random_seed=42)
    assert r_reg["results"][0]["status"] == "completed"
    assert "r2" in r_reg["results"][0]["metrics"]
    assert len(load_benchmark_history()) >= 3


def test_notebook_runner_security_isolation():
    policy = get_notebook_security_policy()
    assert policy["env_isolation"].startswith("Enabled")

    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode="w", encoding="utf-8") as tmp:
        tmp.write("a,b\n1,2\n3,4\n")
        csv_path = tmp.name

    try:
        # 1. Normal execution
        ok_res = execute_notebook_cell_isolated("print(int(df['a'].sum()))", csv_path, timeout_sec=5)
        assert ok_res["ok"] is True, ok_res
        assert ok_res["stdout"].strip() == "4"

        # 2. Infinite loop timeout
        to_res = execute_notebook_cell_isolated("while True:\n    pass", csv_path, timeout_sec=1)
        assert to_res["ok"] is False
        assert "timed out" in to_res["error"].lower()

        # 3. Output size truncation
        big_res = execute_notebook_cell_isolated("print('x' * 15000)", csv_path, timeout_sec=5)
        assert big_res["ok"] is True
        assert big_res["truncated"] is True

        # 4. Blocked imports / file / network access
        for bad_code in ("import os", "import socket", "open('secret.txt')", "__import__('os')"):
            with pytest.raises(ValueError):
                execute_notebook_cell_isolated(bad_code, csv_path)
    finally:
        if os.path.exists(csv_path):
            os.remove(csv_path)


def test_experiment_tracking_and_lineage_api():
    client = TestClient(app)
    df = pd.DataFrame({
        "x1": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] * 3,
        "x2": [2, 3, 4, 5, 6, 7, 8, 9, 10, 11] * 3,
        "target": [0, 0, 0, 0, 0, 1, 1, 1, 1, 1] * 3,
    })
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    r_up = client.post("/api/datasets/upload", files=[("files", ("exp_test.csv", csv_bytes, "text/csv"))])
    assert r_up.status_code == 200
    sid = r_up.json()["session_id"]

    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
        tmp.write(csv_bytes)
        tmp_path = tmp.name

    from app.database.database import SessionLocal
    from app.models.dataset import AnalysisSession
    with SessionLocal() as db:
        sess = db.query(AnalysisSession).filter(AnalysisSession.id == sid).first()
        sess.combined_dataset_path = tmp_path
        sess.agent6_state_json = json.dumps({
            "learning_type": "supervised", "problem_type": "classification",
            "target": "target", "features": ["x1", "x2"], "approved": True,
        })
        db.commit()

    assert client.get(f"/api/analysis/{sid}/agent-7/recommend").status_code == 200
    r_tr = client.post(f"/api/analysis/{sid}/agent-7/train", json={"models": ["Logistic Regression", "Decision Tree"]})
    assert r_tr.status_code == 200
    models = r_tr.json()["trained_models"]

    exp_ids = []
    for m in models:
        r_rec = client.post(f"/api/analysis/{sid}/experiments/record/{m['model_id']}")
        assert r_rec.status_code == 200
        exp_ids.append(r_rec.json()["experiment_id"])

    r_list = client.get(f"/api/analysis/{sid}/experiments")
    assert r_list.status_code == 200
    assert len(r_list.json()) == 2

    r_cmp = client.get(f"/api/analysis/{sid}/experiments/compare?ids={','.join(exp_ids)}")
    assert r_cmp.status_code == 200
    assert r_cmp.json()["comparable"] is True

    r_lin = client.get(f"/api/analysis/{sid}/lineage/full")
    assert r_lin.status_code == 200
    checks = r_lin.json()["integrity_checks"]
    assert len(checks) == 2
    assert all(c["integrity_status"] == "verified" for c in checks)
