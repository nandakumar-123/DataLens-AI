import os
import sys
import numpy as np
import pandas as pd
import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.tools import llm_client
from app.tools.diagnosis import _build_supervised_pipeline, find_optimal_threshold, train_and_evaluate
from app.tools.diagnosis_ai import get_improvement_strategy
from app.tools.forecasting import compute_timeseries_forecast
from app.tools.statistics import run_chi_square_test, run_hypothesis_tests
from sklearn.linear_model import LogisticRegression


def test_llm_cache_and_429_cooldown(monkeypatch):
    llm_client.clear_llm_cache_and_cooldowns()
    calls = []

    def fake_post_sync(url, headers, payload, timeout):
        calls.append(url)
        if "mistral" in url:
            raise RuntimeError("Client error '429 Too Many Requests'")
        return {"choices": [{"message": {"content": "ok-from-groq"}}]}

    monkeypatch.setattr(llm_client, "_post_json_sync", fake_post_sync)
    monkeypatch.setattr(llm_client.settings, "MISTRAL_API_KEY", "fake-m")
    monkeypatch.setattr(llm_client.settings, "GROQ_API_KEY", "fake-g")

    # 1st call hits Mistral (429 -> cooldown), then falls back to Groq and caches
    res1 = llm_client.call_llm_sync([{"role": "user", "content": "hello"}], temperature=0.0)
    assert res1 == "ok-from-groq"
    assert len(calls) == 2

    # 2nd identical call must hit cache (0 network calls!)
    res2 = llm_client.call_llm_sync([{"role": "user", "content": "hello"}], temperature=0.0)
    assert res2 == "ok-from-groq"
    assert len(calls) == 2

    # 3rd DIFFERENT prompt must skip cooling-down Mistral and go straight to Groq (1 call only!)
    res3 = llm_client.call_llm_sync([{"role": "user", "content": "different"}], temperature=0.0)
    assert res3 == "ok-from-groq"
    assert len(calls) == 3
    assert "groq" in calls[-1]
    llm_client.clear_llm_cache_and_cooldowns()


def test_diagnosis_ai_uses_llm_with_cache(monkeypatch):
    from app.tools import llm_client as lc
    lc.clear_llm_cache_and_cooldowns()
    calls = []

    def fake_post_sync(url, headers, payload, timeout):
        calls.append(url)
        return {"choices": [{"message": {"content": '{"action": "reduce_complexity", "reason": "High gap"}'}}]}

    monkeypatch.setattr(lc, "_post_json_sync", fake_post_sync)
    monkeypatch.setattr(lc.settings, "MISTRAL_API_KEY", "fake-m")

    res1 = get_improvement_strategy("Random Forest", train_score=0.95, cv_score=0.70, problem_type="classification", previous_attempts=0)
    res2 = get_improvement_strategy("Random Forest", train_score=0.95, cv_score=0.70, problem_type="classification", previous_attempts=0)
    assert res1["action"] == "reduce_complexity"
    assert res2["action"] == "reduce_complexity"
    assert len(calls) == 1  # Cached on second identical call
    lc.clear_llm_cache_and_cooldowns()


def test_oof_metrics_brier_and_threshold_tuning():
    rng = np.random.default_rng(42)
    n = 60
    x1 = rng.normal(0, 1, n)
    x2 = rng.normal(0, 1, n)
    y = (x1 + 0.5 * x2 > 0.4).astype(int)
    X = pd.DataFrame({"x1": x1, "x2": x2})

    pipe = _build_supervised_pipeline(LogisticRegression(), numeric_scaler="standard")
    tr_score, cv_score, metrics = train_and_evaluate(pipe, X, y, "classification")
    assert metrics["metrics_source"] == "out_of_fold"
    assert "oof_metrics" in metrics
    assert "brier_score" in metrics
    assert 0.0 <= metrics["brier_score"] <= 1.0
    assert 0.15 <= metrics["optimal_threshold"] <= 0.85

    thr, f1 = find_optimal_threshold(np.array([0, 0, 0, 1, 1]), np.array([0.1, 0.2, 0.25, 0.35, 0.9]))
    assert f1 == 1.0
    assert 0.25 <= thr <= 0.35


def test_effect_sizes_and_fisher_exact_fallback():
    # t-test Cohen's d
    df_t = pd.DataFrame({
        "grp": ["A"] * 10 + ["B"] * 10,
        "val": [1, 2, 2, 3, 2, 3, 1, 2, 3, 2, 10, 11, 12, 11, 10, 12, 11, 10, 12, 11],
    })
    res_t = run_hypothesis_tests(df_t, ["val"], ["grp"])
    assert len(res_t) == 1
    assert res_t[0]["effect_size_metric"] == "cohens_d"
    assert res_t[0]["effect_size_label"] == "large"

    # ANOVA eta-squared
    df_a = pd.DataFrame({
        "grp": ["A"] * 6 + ["B"] * 6 + ["C"] * 6,
        "val": [1, 2, 3, 2, 1, 3, 10, 11, 12, 10, 11, 12, 20, 21, 22, 20, 21, 22],
    })
    res_a = run_hypothesis_tests(df_a, ["val"], ["grp"])
    assert len(res_a) == 1
    assert res_a[0]["effect_size_metric"] == "eta_squared"
    assert res_a[0]["effect_size"] > 0.9

    # Sparse 2x2 Chi-square triggers Fisher's exact fallback + Cramér's V
    s1 = pd.Series(["A", "A", "A", "A", "B", "B", "B", "B"])
    s2 = pd.Series(["X", "X", "X", "Y", "Y", "Y", "Y", "X"])
    chi = run_chi_square_test(s1, s2, "s1", "s2")
    assert chi is not None
    assert chi["effect_size_metric"] == "cramers_v"
    assert chi["test_used"] == "fisher_exact"
    assert chi["fisher_exact_p_value"] is not None
    assert 0.0 <= chi["fisher_exact_p_value"] <= 1.0


def test_forecast_backtest_metrics():
    dates = pd.date_range("2025-01-01", periods=20, freq="D").strftime("%Y-%m-%d").tolist()
    vals = [10.0 + 2.0 * i for i in range(20)]
    df = pd.DataFrame({"date": dates, "sales": vals})
    fc = compute_timeseries_forecast(df, date_col="date", metric_col="sales", horizon=5)
    bt = fc["backtest_metrics"]
    assert bt is not None
    assert bt["holdout_periods"] >= 2
    assert bt["mae"] < 0.01
    assert bt["rmse"] < 0.01
    assert bt["mape"] < 0.1
