import io
import json
from unittest.mock import patch, AsyncMock
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _create_session_with_csv():
    df = pd.DataFrame({
        "age": [25, 30, 35, 40, 45, 50, 55, 60, 28, 33, 42, 48, 52, 58, 22, 37],
        "income": [30000, 35000, 40000, 50000, 55000, 60000, 65000, 70000, 32000, 38000, 52000, 57000, 62000, 68000, 28000, 45000],
        "segment": ["A", "A", "B", "B", "A", "B", "A", "B", "A", "B", "A", "B", "A", "B", "A", "B"],
        "churn": [0, 0, 1, 1, 0, 1, 1, 1, 0, 0, 1, 1, 0, 1, 0, 1],
    })
    buf = io.BytesIO(df.to_csv(index=False).encode("utf-8"))
    res = client.post(
        "/api/datasets/upload",
        files=[("files", ("test_churn.csv", buf, "text/csv"))],
    )
    assert res.status_code == 200
    return res.json()["session_id"]


@patch("app.api.routes.agent6.recommend_learning_type", new_callable=AsyncMock)
@patch("app.api.routes.agent6.recommend_features_target", new_callable=AsyncMock)
@patch("app.api.routes.agent7.recommend_models", new_callable=AsyncMock)
@patch("app.api.routes.agent7.explain_results", new_callable=AsyncMock)
@patch("app.api.routes.agent4.generate_statistical_summary", new_callable=AsyncMock)
@patch("app.api.routes.agent4.answer_statistical_question", new_callable=AsyncMock)
@patch("app.api.routes.agent2.recommend_cleaning", new_callable=AsyncMock)
def test_full_agent_pipeline_3_through_8(
    mock_clean_rec,
    mock_ask_stat,
    mock_stat_summary,
    mock_explain,
    mock_rec_models,
    mock_rec_xy,
    mock_rec_lt,
):
    mock_clean_rec.return_value = {"recommendations": {"missing": {}, "outliers": {}, "duplicates": {"method": "keep", "reason": "ok"}}, "ai_summary": "Clean"}
    mock_stat_summary.return_value = "Summary grounded in stats."
    mock_ask_stat.return_value = "Mean age is 41.1."
    mock_rec_lt.return_value = {"learning_type": "supervised", "reason": "Target churn exists."}
    mock_rec_xy.return_value = {"target": "churn", "features": ["age", "income", "segment"], "reason": "Best predictors."}
    mock_rec_models.return_value = [{"name": "Logistic Regression", "reason": "Fast baseline"}]
    mock_explain.return_value = "Logistic Regression achieved solid CV accuracy."

    session_id = _create_session_with_csv()

    # Agent 1 (single dataset)
    r1 = client.post(f"/api/analysis/{session_id}/agent-1/profile")
    assert r1.status_code == 200
    assert r1.json()["status"] == "completed"

    # Agent 2 analyze + clean
    r2_a = client.post(f"/api/analysis/{session_id}/agent-2/analyze")
    assert r2_a.status_code == 200
    r2_c = client.post(f"/api/analysis/{session_id}/agent-2/clean", json={"duplicates": "remove", "missing": {}, "outliers": {}})
    assert r2_c.status_code == 200

    # Agent 3 validate + download
    r3_v = client.get(f"/api/analysis/{session_id}/agent-3/validate")
    assert r3_v.status_code == 200
    assert r3_v.json()["rows"] == 16
    r3_d = client.get(f"/api/analysis/{session_id}/agent-3/download")
    assert r3_d.status_code == 200
    assert "age,income,segment,churn" in r3_d.text

    # Agent 4 analyze + ask
    r4_a = client.post(f"/api/analysis/{session_id}/agent-4/analyze")
    assert r4_a.status_code == 200
    assert r4_a.json()["rows"] == 16
    r4_q = client.post(f"/api/analysis/{session_id}/agent-4/ask", json={"question": "What is mean age?"})
    assert r4_q.status_code == 200
    assert "Mean age" in r4_q.json()["answer"]

    # Agent 6 analyze + learning-type + config
    r6_a = client.post(f"/api/analysis/{session_id}/agent-6/analyze")
    assert r6_a.status_code == 200
    r6_lt = client.post(f"/api/analysis/{session_id}/agent-6/learning-type", json={"learning_type": "supervised"})
    assert r6_lt.status_code == 200
    r6_cfg = client.post(f"/api/analysis/{session_id}/agent-6/config", json={"target": "churn", "features": ["age", "income", "segment"]})
    assert r6_cfg.status_code == 200

    # Agent 7 recommend + train + result + predict
    r7_rec = client.get(f"/api/analysis/{session_id}/agent-7/recommend")
    assert r7_rec.status_code == 200
    assert r7_rec.json()["problem_type"] == "classification"

    r7_train = client.post(f"/api/analysis/{session_id}/agent-7/train", json={"models": ["Logistic Regression"]})
    assert r7_train.status_code == 200
    trained = r7_train.json()["trained_models"]
    assert len(trained) >= 1
    model_id = trained[0]["model_id"]

    r7_res = client.get(f"/api/analysis/{session_id}/agent-7/result")
    assert r7_res.status_code == 200

    r7_pred = client.post(
        f"/api/analysis/{session_id}/agent-7/predict/{model_id}",
        json={"features": {"age": 35, "income": 45000, "segment": "A"}},
    )
    assert r7_pred.status_code == 200
    assert "prediction" in r7_pred.json()

    # Agent 8 run + result + downloads
    with patch("app.tools.llm_client.is_llm_available", return_value=False):
        r8_run = client.post(f"/api/analysis/{session_id}/agent-8/run")
    assert r8_run.status_code == 200

    r8_res = client.get(f"/api/analysis/{session_id}/agent-8/result")
    assert r8_res.status_code == 200
    dq = r8_res.json()["raw_data"]["data_quality"]
    assert dq["score_before"] != "N/A"
    assert dq["score_after"] != "N/A"

    for fmt in ("md", "csv", "pdf", "pptx"):
        r8_dl = client.get(f"/api/analysis/{session_id}/agent-8/download?format={fmt}")
        assert r8_dl.status_code == 200
        assert len(r8_dl.content) > 0


def test_error_paths_invalid_session():
    bad_id = "nonexistent-session-id"
    assert client.get(f"/api/analysis/{bad_id}/agent-3/validate").status_code == 404
    assert client.post(f"/api/analysis/{bad_id}/agent-4/ask", json={"question": "hi"}).status_code == 404
    assert client.get(f"/api/analysis/{bad_id}/agent-7/result").status_code == 404
    assert client.get(f"/api/analysis/{bad_id}/agent-8/result").status_code == 404
