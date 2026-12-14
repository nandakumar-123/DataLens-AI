import io
from unittest.mock import AsyncMock, patch
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.mcp.client_manager import call_mcp_tool
from app.tools.audit import verify_llm_numbers
from app.tools.automl import train_unsupervised
from app.tools.discovery import discover_anomalies_and_patterns
from app.tools.ml_prep import detect_leakage
from app.tools.quality import analyze_quality, apply_cleaning, preview_cleaning

client = TestClient(app)


def test_advanced_data_quality_dimensions_semantic_and_preview():
    df = pd.DataFrame({
        "user_id": [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111],
        "gender": ["Male", "male ", "Female", "female", "Male", "Female", "Male", "Female", "Male", "Female", "Male"],
        "price": ["$10.50", "$20.00", "$15.00", "$12.00", "$18.00", "$22.00", "$14.00", "$11.00", "$19.00", "$25.00", "$13.00"],
        "age": [25, 30, -5, 40, 32, 28, 36, 45, 29, 31, 30],
    })
    rep = analyze_quality(df)
    assert "dimensions" in rep
    assert set(rep["dimensions"].keys()) == {"completeness", "uniqueness", "validity", "consistency", "ml_readiness"}
    intel = rep["intelligence"]
    assert intel["semantic_types"]["user_id"] == "id_key"
    assert intel["semantic_types"]["price"] == "currency"
    assert "gender" in intel["consistency_issues"]
    assert "age" in intel["validity_issues"]
    assert intel["validity_issues"]["age"]["type"] == "negative_domain_violation"

    decisions = {
        "duplicates": "keep",
        "missing": {},
        "outliers": {},
        "normalize_text": {"gender": "trim_case"},
        "coerce_types": {"price": "currency"},
    }
    sim = preview_cleaning(df, decisions)
    assert sim["rows_before"] == 11
    assert sim["rows_after"] == 11
    assert len(sim["sample_changes"]) > 0

    cleaned = apply_cleaning(df, decisions)
    assert pd.api.types.is_numeric_dtype(cleaned["price"])
    assert set(cleaned["gender"].unique()) == {"Male", "Female"}


def test_discovery_anomalies_patterns_and_numeric_verifier():
    rng = np.random.default_rng(42)
    n = 60
    tenure = np.concatenate([rng.integers(1, 5, size=25), rng.integers(24, 60, size=35)])
    spend = np.concatenate([rng.normal(20, 4, size=25), rng.normal(80, 8, size=35)])
    churn = np.concatenate([np.ones(22, dtype=int), np.zeros(3, dtype=int), np.zeros(32, dtype=int), np.ones(3, dtype=int)])
    dates = pd.date_range("2025-01-01", periods=n, freq="D").astype(str)

    # Inject clear multivariate anomaly
    spend[0] = 500.0
    tenure[0] = 1

    df = pd.DataFrame({"date": dates, "tenure": tenure, "spend": spend, "churn": churn})
    disc = discover_anomalies_and_patterns(df, target_col="churn")
    assert disc["multivariate_anomalies"]["total_flagged"] >= 1
    assert any(str(a["row_index"]) == "0" for a in disc["multivariate_anomalies"]["top_anomalies"])
    assert len(disc["pattern_rules"]) >= 1
    assert len(disc["time_trends"]) >= 1

    stats_ref = {"rows": 60, "mean_spend": 55.25, "accuracy": 0.912}
    ok_check = verify_llm_numbers("Across 60 rows, average spend is 55.25 and accuracy reached 91.2%.", stats_ref)
    assert ok_check["verified"] is True

    bad_check = verify_llm_numbers("Across 999 rows, average spend jumped to 412.88.", stats_ref)
    assert bad_check["verified"] is False
    assert "999" in bad_check["unmatched_numbers"]


def test_categorical_leakage_and_unsupervised_anomaly_metrics():
    df = pd.DataFrame({
        "f1": [10, 20, 30, 40, 50, 60, 70, 80, 15, 25, 35, 45, 55, 65, 75, 85],
        "f2": [1.1, 2.2, 1.5, 2.5, 1.3, 2.4, 1.6, 2.8, 1.2, 2.1, 1.4, 2.6, 1.3, 2.3, 1.7, 2.9],
        "leak_reason": ["ok", "fail", "ok", "fail", "ok", "fail", "ok", "fail", "ok", "fail", "ok", "fail", "ok", "fail", "ok", "fail"],
        "approved": [1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0],
    })
    leaks = detect_leakage(df, "approved", ["f1", "f2", "leak_reason"])
    assert any(w["feature"] == "leak_reason" for w in leaks)

    res_iso = train_unsupervised("Isolation Forest", df[["f1", "f2"]], ["f1", "f2"])
    assert "anomaly_count" in res_iso["metrics"]
    assert "anomaly_pct" in res_iso["metrics"]


@patch("app.api.routes.agent6.recommend_learning_type", new_callable=AsyncMock)
@patch("app.api.routes.agent6.recommend_features_target", new_callable=AsyncMock)
@patch("app.api.routes.agent7.recommend_models", new_callable=AsyncMock)
@patch("app.api.routes.agent7.explain_results", new_callable=AsyncMock)
@patch("app.api.routes.agent4.generate_statistical_summary", new_callable=AsyncMock)
@patch("app.api.routes.agent2.recommend_cleaning", new_callable=AsyncMock)
def test_auto_retrain_xai_drift_lineage_and_recipe_pipeline(
    mock_clean_rec,
    mock_stat_sum,
    mock_explain,
    mock_rec_models,
    mock_rec_xy,
    mock_rec_lt,
):
    mock_clean_rec.return_value = {"recommendations": {"missing": {}, "outliers": {}, "duplicates": {"method": "keep", "reason": "ok"}}, "ai_summary": "Clean"}
    mock_stat_sum.return_value = "Analyzed 80 rows cleanly."
    mock_rec_lt.return_value = {"learning_type": "supervised", "reason": "Target present."}
    mock_rec_xy.return_value = {"target": "label", "features": ["x1", "x2"], "reason": "Predictors."}
    mock_rec_models.return_value = [{"name": "Logistic Regression", "reason": "Baseline"}]
    mock_explain.return_value = "Models trained and evaluated."

    # Non-linear XOR pattern where linear Logistic Regression alone scores near ~50%,
    # triggering Stage 3 automatic model-switching retrain to tree/boosting models -> ~90%+ CV!
    rng = np.random.default_rng(7)
    x1 = rng.uniform(-10, 10, size=80)
    x2 = rng.uniform(-10, 10, size=80)
    label = ((x1 * x2) > 0).astype(int)
    train_df = pd.DataFrame({"x1": x1, "x2": x2, "label": label})

    buf = io.BytesIO(train_df.to_csv(index=False).encode("utf-8"))
    up = client.post("/api/datasets/upload", files=[("files", ("xor_data.csv", buf, "text/csv"))])
    assert up.status_code == 200
    sid = up.json()["session_id"]

    assert client.post(f"/api/analysis/{sid}/agent-1/profile").status_code == 200
    r2_prev = client.post(f"/api/analysis/{sid}/agent-2/preview-clean", json={"duplicates": "remove", "missing": {}, "outliers": {}})
    assert r2_prev.status_code == 200
    assert r2_prev.json()["rows_before"] == 80

    assert client.post(f"/api/analysis/{sid}/agent-2/analyze").status_code == 200
    assert client.post(f"/api/analysis/{sid}/agent-2/clean", json={"duplicates": "remove", "missing": {}, "outliers": {}}).status_code == 200

    r4 = client.post(f"/api/analysis/{sid}/agent-4/analyze")
    assert r4.status_code == 200
    assert "discovery" in r4.json()
    assert r4.json()["ai_verification"]["verified"] is True

    assert client.post(f"/api/analysis/{sid}/agent-6/analyze").status_code == 200
    assert client.post(f"/api/analysis/{sid}/agent-6/learning-type", json={"learning_type": "supervised"}).status_code == 200
    assert client.post(f"/api/analysis/{sid}/agent-6/config", json={"target": "label", "features": ["x1", "x2"]}).status_code == 200
    assert client.get(f"/api/analysis/{sid}/agent-7/recommend").status_code == 200

    # Train only linear Logistic Regression -> Stage 3 auto-retrain should trigger automatically!
    r7 = client.post(f"/api/analysis/{sid}/agent-7/train", json={"models": ["Logistic Regression"]})
    assert r7.status_code == 200
    body7 = r7.json()
    assert body7["retrain_triggered"] is True
    assert len(body7["trained_models"]) > 1
    assert body7["best_model"]["cv_score"] >= 0.72
    best_id = body7["best_model"]["model_id"]

    # Out-of-range prediction + Local XAI check
    r_pred = client.post(f"/api/analysis/{sid}/agent-7/predict/{best_id}", json={"features": {"x1": 999.0, "x2": 5.0}})
    assert r_pred.status_code == 200
    pred_body = r_pred.json()
    assert "local_explanations" in pred_body
    assert pred_body["drift_monitoring"]["status"] == "warning"

    # Batch scoring + PSI/KS drift check
    shifted_df = pd.DataFrame({"x1": rng.uniform(50, 100, size=25), "x2": rng.uniform(50, 100, size=25)})
    batch_buf = io.BytesIO(shifted_df.to_csv(index=False).encode("utf-8"))
    r_batch = client.post(
        f"/api/analysis/{sid}/agent-7/predict-batch/{best_id}",
        files={"file": ("shifted.csv", batch_buf, "text/csv")},
    )
    assert r_batch.status_code == 200
    batch_body = r_batch.json()
    assert batch_body["rows_scored"] == 25
    assert batch_body["drift_report"]["overall_status"] in ("Moderate Drift", "Significant Drift")

    # Unified lineage + recipe export
    r_lin = client.get(f"/api/analysis/{sid}/lineage")
    assert r_lin.status_code == 200
    lin = r_lin.json()
    assert len(lin["sources"]) == 1
    assert len(lin["versions"]) >= 2
    assert lin["ml_lineage"]["retrain_triggered"] is True

    r_rec = client.get(f"/api/analysis/{sid}/lineage/recipe")
    assert r_rec.status_code == 200
    assert "replay_cleaning" in r_rec.json()["python_script"]


@pytest.mark.anyio
async def test_new_mcp_intelligence_tools(tmp_path):
    csv_path = tmp_path / "intel.csv"
    pd.DataFrame({
        "id": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
        "val": [10, 12, 11, 13, 12, 11, 10, 12, 11, 500],
        "grp": ["A", "a", "B", "A", "B", "A", "B", "A", "B", "A"],
    }).to_csv(csv_path, index=False)

    q_res = await call_mcp_tool("mysql", "analyze_data_quality_intelligence", {"file_path": str(csv_path)})
    assert "dimensions" in q_res
    assert "consistency_issues" in q_res["intelligence"]

    d_res = await call_mcp_tool("mysql", "discover_anomalies_and_patterns_tool", {"file_path": str(csv_path)})
    assert "multivariate_anomalies" in d_res


def test_business_analytics_pptx_generation_and_content(tmp_path):
    from pptx import Presentation
    from app.tools.agent8_reporting import generate_agent8_report_data
    from app.tools.agent8_ppt import generate_pptx

    csv_path = tmp_path / "sales_business.csv"
    df = pd.DataFrame({
        "Order_Date": ["2025-01-10", "2025-02-12", "2025-03-14", "2025-04-16", "2025-05-18", "2025-06-20"],
        "Region": ["North", "South", "North", "East", "West", "North"],
        "Product": ["Pro", "Core", "Pro", "Core", "Enterprise", "Enterprise"],
        "Customer_ID": ["C1", "C2", "C3", "C4", "C5", "C6"],
        "Quantity": [10, 5, 14, 7, 18, 22],
        "Sales": [1200.0, 450.0, 1680.0, 620.0, 2900.0, 3400.0],
        "Profit": [320.0, 90.0, 480.0, 140.0, 910.0, 1080.0],
    })
    df.to_csv(csv_path, index=False)

    session_data = {
        "dataset_path": str(csv_path),
        "agent2_state": {
            "initial_report": {
                "score": 82.0,
                "issues": {"total_missing": 2, "duplicates": 1},
                "dimensions": {"completeness": 88.0, "uniqueness": 90.0, "validity": 95.0, "consistency": 92.0, "ml_readiness": 85.0},
            },
            "current_report": {
                "score": 98.5,
                "issues": {"total_missing": 0, "duplicates": 0},
                "dimensions": {"completeness": 100.0, "uniqueness": 100.0, "validity": 98.0, "consistency": 97.5, "ml_readiness": 97.0},
            },
        },
        "agent4_state": {
            "correlations": {"strongest_positive": [{"feature_a": "Quantity", "feature_b": "Sales", "correlation": 0.985}]},
            "descriptive": [{"column": "Sales", "mean": 1708.33}],
            "hypothesis_tests": [{"test_name": "Pearson r", "variables": "Quantity vs Sales", "p_value": 0.0003, "significant": True, "interpretation": "Strong positive link"}],
            "discovery": {
                "multivariate_anomalies": {"total_flagged": 1, "anomaly_rate_pct": 16.7, "top_anomalies": [{"row_index": 5, "reasons": ["High Profit spike"]}]},
                "pattern_rules": [{"summary": "North Region orders above 12 units average higher Profit."}],
            },
        },
        "agent6_state": {"learning_type": "supervised", "target": "Profit"},
        "agent7_state": {
            "learning_type": "supervised",
            "problem_type": "regression",
            "retrain_triggered": True,
            "retrain_notes": ["Retrained with tree ensemble for higher CV accuracy."],
            "best_model": {
                "name": "Random Forest Regressor",
                "cv_score": 0.912,
                "main_score": 0.945,
                "generalization_gap": 0.033,
                "status": "Well Generalized",
                "metrics": {"r2": 0.912},
                "feature_importances": [
                    {"feature": "Sales", "importance": 0.64, "percentage": 64.0},
                    {"feature": "Quantity", "importance": 0.36, "percentage": 36.0},
                ],
            },
            "trained_models": [
                {"name": "Random Forest Regressor", "main_score": 0.945, "cv_score": 0.912, "generalization_gap": 0.033, "status": "Well Generalized"},
                {"name": "Linear Regression", "main_score": 0.81, "cv_score": 0.78, "generalization_gap": 0.03, "status": "Baseline"},
            ],
        },
    }

    with patch("app.tools.llm_client.is_llm_available", return_value=False):
        report_data = generate_agent8_report_data(session_data)

    raw = report_data["raw_data"]
    assert raw["dataset_type"] == "business"
    assert len(raw["ml_results"]["feature_importance"]) == 2
    assert raw["ml_results"]["retrain_triggered"] is True
    assert len(report_data["ai_insights"]["key_findings"]) >= 3
    assert len(report_data["ai_insights"]["recommendations"]) >= 3

    ppt_stream = generate_pptx(report_data)
    prs = Presentation(ppt_stream)
    # Cover + Exec Summary + KPIs + Quality + Charts + Statistical/Discovery + AutoML + Key Findings
    assert len(prs.slides) >= 7
    slide_texts = [" ".join(sh.text for sh in s.shapes if sh.has_text_frame) for s in prs.slides]
    assert "BUSINESS ANALYTICS REPORT" in slide_texts[0]
    assert any("5-DIMENSION QUALITY BREAKDOWN" in t for t in slide_texts)
    assert any("FEATURE IMPORTANCE (XAI)" in t for t in slide_texts)
    assert any("ACTIONABLE RECOMMENDATIONS" in t for t in slide_texts)


def test_phase1_diagnostics_bundle_and_notebook_export(tmp_path):
    import json
    import zipfile
    from app.tools.automl import evaluate_classification, evaluate_regression
    from app.tools.agent8_notebook import generate_notebook

    cls_m = evaluate_classification([0, 1, 0, 1, 1, 0], [0, 1, 0, 1, 0, 0], np.array([[0.9, 0.1], [0.2, 0.8], [0.8, 0.2], [0.1, 0.9], [0.6, 0.4], [0.85, 0.15]]))
    assert "roc_curve" in cls_m and len(cls_m["roc_curve"]) >= 2
    assert "confusion_matrix" in cls_m

    reg_m = evaluate_regression([10.0, 20.0, 30.0, 40.0, 50.0], [11.0, 19.0, 29.0, 41.0, 48.0])
    assert len(reg_m["residual_points"]) == 5
    assert len(reg_m["residual_histogram"]) >= 1

    nb_io = generate_notebook({
        "raw_data": {
            "dataset_type": "business",
            "dataset_overview": {"rows": 100, "columns": 5},
            "data_quality": {"score_before": 80, "score_after": 98},
            "kpis": [{"name": "Total Sales", "value": "$12,000"}],
            "ml_results": {"requested": True, "target": "Sales", "best_model": "Random Forest", "cv_score": 0.91, "status": "Excellent Fit", "feature_importance": [{"feature": "Qty"}]},
        },
        "ai_insights": {
            "executive_summary": "Strong sales growth.",
            "key_findings": ["Qty drives sales."],
            "recommendations": ["Monitor drift."],
            "conclusion": "Ready.",
        },
    })
    nb = json.loads(nb_io.read().decode("utf-8"))
    assert nb["nbformat"] == 4
    assert len(nb["cells"]) >= 6

    # Verify deploy bundle endpoint on a trained session
    rng = np.random.default_rng(11)
    df = pd.DataFrame({"a": rng.normal(size=30), "b": rng.normal(size=30)})
    df["y"] = (df["a"] > 0).astype(int)
    buf = io.BytesIO(df.to_csv(index=False).encode("utf-8"))
    up = client.post("/api/datasets/upload", files=[("files", ("diag.csv", buf, "text/csv"))])
    sid = up.json()["session_id"]
    with patch("app.api.routes.agent6.recommend_learning_type", new_callable=AsyncMock) as m_lt, \
         patch("app.api.routes.agent6.recommend_features_target", new_callable=AsyncMock) as m_xy, \
         patch("app.api.routes.agent7.recommend_models", new_callable=AsyncMock) as m_rm, \
         patch("app.api.routes.agent7.explain_results", new_callable=AsyncMock) as m_ex:
        m_lt.return_value = {"learning_type": "supervised", "reason": "ok"}
        m_xy.return_value = {"target": "y", "features": ["a", "b"], "reason": "ok"}
        m_rm.return_value = [{"name": "Logistic Regression", "reason": "ok"}]
        m_ex.return_value = "ok"
        client.post(f"/api/analysis/{sid}/agent-1/profile")
        client.post(f"/api/analysis/{sid}/agent-6/analyze")
        client.post(f"/api/analysis/{sid}/agent-6/learning-type", json={"learning_type": "supervised"})
        client.post(f"/api/analysis/{sid}/agent-6/config", json={"target": "y", "features": ["a", "b"]})
        client.get(f"/api/analysis/{sid}/agent-7/recommend")
        r7 = client.post(f"/api/analysis/{sid}/agent-7/train", json={"models": ["Logistic Regression"]})
        mid = r7.json()["best_model"]["model_id"]
        rb = client.get(f"/api/analysis/{sid}/agent-7/bundle/{mid}")
        assert rb.status_code == 200
        with zipfile.ZipFile(io.BytesIO(rb.content), "r") as zf:
            names = set(zf.namelist())
            assert {"model.joblib", "predict.py", "requirements_inference.txt", "README.md"}.issubset(names)

        with patch("app.tools.llm_client.is_llm_available", return_value=False):
            client.post(f"/api/analysis/{sid}/agent-8/run")
        r_nb = client.get(f"/api/analysis/{sid}/agent-8/download?format=ipynb")
        assert r_nb.status_code == 200
        assert json.loads(r_nb.content.decode("utf-8"))["nbformat"] == 4

        # Verify LLM provider catalog (never exposes keys) + Notebook Copilot cell persistence
        r_prov = client.get("/api/analysis/llm-providers")
        assert r_prov.status_code == 200
        prov_ids = {p["id"] for p in r_prov.json()["providers"]}
        assert {"auto", "mistral", "groq", "grok"}.issubset(prov_ids)
        assert any(pid.startswith("gemini") for pid in prov_ids)

        with patch("app.api.routes.agent8.is_llm_available", return_value=False):
            r_nb_chat = client.post(
                f"/api/analysis/{sid}/agent-8/notebook-chat",
                json={"message": "Summarize top columns", "provider": "gemini-3.8-flash"},
            )
        assert r_nb_chat.status_code == 200
        assert r_nb_chat.json()["total_custom_cells"] == 1

        r_nb2 = client.get(f"/api/analysis/{sid}/agent-8/download?format=ipynb")
        assert r_nb2.status_code == 200
        nb2 = json.loads(r_nb2.content.decode("utf-8"))
        assert any("Data Exploration Cell" in "".join(c.get("source", [])) for c in nb2["cells"])


def test_phase2_and_phase3_filters_forecast_feature_eng_and_snapshot(tmp_path):
    df = pd.DataFrame({
        "order_date": ["2025-01-05", "2025-02-05", "2025-03-05", "2025-04-05", "2025-05-05", "2025-06-05", "2025-07-05", "2025-08-05", "2025-09-05", "2025-10-05"],
        "region": ["North", "North", "South", "North", "South", "North", "South", "North", "South", "North"],
        "sales": [100.0, 120.0, 140.0, 160.0, 180.0, 200.0, 220.0, 240.0, 260.0, 2800.0],
        "target_cls": [0, 0, 0, 0, 0, 1, 1, 1, 1, 1],
    })
    buf = io.BytesIO(df.to_csv(index=False).encode("utf-8"))
    up = client.post("/api/datasets/upload", files=[("files", ("ts_sales.csv", buf, "text/csv"))])
    assert up.status_code == 200
    sid = up.json()["session_id"]

    assert client.post(f"/api/analysis/{sid}/agent-1/profile").status_code == 200

    # Agent 5 Interactive Explore & Cohort Filter
    r5_exp = client.get(f"/api/analysis/{sid}/agent-5/explore?filter_col=region&filter_val=North")
    assert r5_exp.status_code == 200
    assert r5_exp.json()["rows"] == 6
    assert "order_date" in r5_exp.json()["date_columns"]

    # Agent 5 Time-Series Forecast
    r5_fc = client.post(f"/api/analysis/{sid}/agent-5/forecast", json={"date_column": "order_date", "metric_column": "sales", "horizon": 6})
    assert r5_fc.status_code == 200
    assert len(r5_fc.json()["points"]) == 16

    # Agent 6 Feature Engineering Suggestions & Apply
    with patch("app.api.routes.agent6.recommend_learning_type", new_callable=AsyncMock) as m_lt, \
         patch("app.api.routes.agent6.recommend_features_target", new_callable=AsyncMock) as m_xy:
        m_lt.return_value = {"learning_type": "supervised", "reason": "ok"}
        m_xy.return_value = {"target": "target_cls", "features": ["order_date", "sales"], "reason": "ok"}
        client.post(f"/api/analysis/{sid}/agent-6/analyze")
        client.post(f"/api/analysis/{sid}/agent-6/learning-type", json={"learning_type": "supervised"})
        r6_cfg = client.post(f"/api/analysis/{sid}/agent-6/config", json={"target": "target_cls", "features": ["order_date", "sales"]})
        assert r6_cfg.status_code == 200
        suggestions = r6_cfg.json().get("feature_engineering_suggestions", [])
        assert len(suggestions) >= 1
        r6_eng = client.post(f"/api/analysis/{sid}/agent-6/engineer", json={"operation_ids": [suggestions[0]["id"]]})
        assert r6_eng.status_code == 200
        assert len(r6_eng.json()["added_columns"]) >= 1

    # Agent 8 Shareable Snapshot
    with patch("app.tools.llm_client.is_llm_available", return_value=False):
        client.post(f"/api/analysis/{sid}/agent-8/run")
    r8_snap = client.get(f"/api/analysis/{sid}/agent-8/snapshot")
    assert r8_snap.status_code == 200
    assert r8_snap.json()["session_id"] == sid
    assert "kpis" in r8_snap.json()


