import os
import sys
import joblib
import numpy as np
import pandas as pd
import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.tools.automl import (
    _should_accept_candidate,
    decode_predictions,
    format_class_probabilities,
    improve_single_model,
    train_supervised,
    train_voting_ensemble,
)
from app.tools.diagnosis import _safe_cv_splitter, _safe_train_test_split, prepare_supervised_xy
from app.tools.feature_engineering import DataLensFeatureEngineer


def _make_mixed_df(n: int = 80, seed: int = 42, multiclass: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    cats = [f"city_{i % 12}" for i in range(n)]
    num1 = rng.normal(50, 15, n)
    num2 = rng.uniform(1, 100, n)
    if multiclass:
        y = np.where(num1 > 58, "High", np.where(num1 < 42, "Low", "Medium"))
    else:
        y = np.where(num1 + 0.2 * num2 > 60, "Approved", "Rejected")
    return pd.DataFrame({
        "num1": num1,
        "num2": num2,
        "city": cats,
        "target": y,
    })


def test_1_worse_tuned_candidate_does_not_replace_baseline():
    accepted, reason = _should_accept_candidate(
        base_cv=0.88,
        base_gap=0.03,
        cand_cv=0.80,
        cand_gap=0.02,
        is_overfitting=False,
    )
    assert accepted is False
    assert "Rejected" in reason


def test_2_better_tuned_candidate_replaces_baseline():
    accepted, reason = _should_accept_candidate(
        base_cv=0.72,
        base_gap=0.04,
        cand_cv=0.81,
        cand_gap=0.03,
        is_overfitting=False,
    )
    assert accepted is True
    assert "Accepted" in reason


def test_3_overfitting_candidate_handling():
    # Regularized candidate reduces gap materially with tiny CV drop -> accepted
    acc1, _ = _should_accept_candidate(
        base_cv=0.82,
        base_gap=0.18,
        cand_cv=0.815,
        cand_gap=0.04,
        is_overfitting=True,
    )
    assert acc1 is True

    # Candidate with large CV drop even when overfitting -> rejected
    acc2, _ = _should_accept_candidate(
        base_cv=0.82,
        base_gap=0.18,
        cand_cv=0.70,
        cand_gap=0.02,
        is_overfitting=True,
    )
    assert acc2 is False


def test_4_frequency_mappings_persist_in_baseline_training(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = _make_mixed_df(n=60)
    res = train_supervised("Logistic Regression", df, ["num1", "num2", "city"], "target", "classification")
    pipe = joblib.load(res["path"])
    assert "feature_engineer" in pipe.named_steps
    fe = pipe.named_steps["feature_engineer"]
    assert "city" in fe.freq_maps_
    assert fe.freq_maps_["city"]["city_0"] > 0.0


def test_5_frequency_mappings_persist_in_improved_training(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = _make_mixed_df(n=60)
    res = improve_single_model("Logistic Regression", df, ["num1", "num2", "city"], "target", "classification")
    pipe = joblib.load(res["path"])
    assert "feature_engineer" in pipe.named_steps
    fe = pipe.named_steps["feature_engineer"]
    assert "city" in fe.freq_maps_
    assert abs(sum(fe.freq_maps_["city"].values()) - 1.0) < 1e-6


def test_6_voting_ensemble_preprocessing_consistency(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = _make_mixed_df(n=60)
    res = train_voting_ensemble(
        ["Logistic Regression", "Decision Tree"],
        df,
        ["num1", "num2", "city"],
        "target",
        "classification",
    )
    assert res is not None
    pipe = joblib.load(res["path"])
    assert "feature_engineer" in pipe.named_steps
    assert "city" in pipe.named_steps["feature_engineer"].freq_maps_
    preds = decode_predictions(pipe, pipe.predict(df[["num1", "num2", "city"]].head(3)), res["class_labels"])
    assert all(p in {"Approved", "Rejected"} for p in preds)


def test_7_unknown_category_handling(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = _make_mixed_df(n=60)
    res = train_supervised("Logistic Regression", df, ["num1", "num2", "city"], "target", "classification")
    pipe = joblib.load(res["path"])
    unseen_df = pd.DataFrame([{"num1": 55.0, "num2": 40.0, "city": "brand_new_unseen_city"}])
    fe_out = pipe.named_steps["feature_engineer"].transform(unseen_df)
    assert float(fe_out["city_freq"].iloc[0]) == 0.0
    pred = pipe.predict(unseen_df)
    assert len(pred) == 1


def test_8_single_row_and_batch_prediction_consistency(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = _make_mixed_df(n=60)
    res = train_supervised("Logistic Regression", df, ["num1", "num2", "city"], "target", "classification")
    pipe = joblib.load(res["path"])
    batch = df[["num1", "num2", "city"]].head(5).copy()
    batch_preds = decode_predictions(pipe, pipe.predict(batch), res["class_labels"])
    batch_probs = pipe.predict_proba(batch)
    for i in range(len(batch)):
        single = batch.iloc[[i]]
        single_pred = decode_predictions(pipe, pipe.predict(single), res["class_labels"])[0]
        single_prob = pipe.predict_proba(single)[0]
        assert single_pred == batch_preds[i]
        assert np.allclose(single_prob, batch_probs[i], atol=1e-7)


def test_9_binary_string_classification_label_decoding(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = _make_mixed_df(n=50, multiclass=False)
    res = train_supervised("Logistic Regression", df, ["num1", "num2", "city"], "target", "classification")
    assert set(res["class_labels"]) == {"Approved", "Rejected"}
    pipe = joblib.load(res["path"])
    decoded = decode_predictions(pipe, pipe.predict(df[["num1", "num2", "city"]].head(5)), res["class_labels"])
    assert all(lbl in {"Approved", "Rejected"} for lbl in decoded)


def test_10_multiclass_string_classification_label_decoding(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = _make_mixed_df(n=75, multiclass=True)
    res = train_supervised("Random Forest", df, ["num1", "num2", "city"], "target", "classification")
    assert set(res["class_labels"]) == {"High", "Low", "Medium"}
    pipe = joblib.load(res["path"])
    decoded = decode_predictions(pipe, pipe.predict(df[["num1", "num2", "city"]].head(8)), res["class_labels"])
    assert all(lbl in {"High", "Low", "Medium"} for lbl in decoded)


def test_11_probability_class_ordering(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = _make_mixed_df(n=75, multiclass=True)
    res = train_supervised("Logistic Regression", df, ["num1", "num2", "city"], "target", "classification")
    pipe = joblib.load(res["path"])
    probs = pipe.predict_proba(df[["num1", "num2", "city"]].head(1))[0]
    prob_map = format_class_probabilities(pipe, probs, res["class_labels"])
    assert set(prob_map.keys()) == {"High", "Low", "Medium"}
    assert abs(sum(prob_map.values()) - 1.0) < 1e-4


def test_12_minority_class_with_two_samples(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = _make_mixed_df(n=24, multiclass=False)
    df.loc[df.index[:22], "target"] = "Majority"
    df.loc[df.index[22:], "target"] = "Rare"
    X, y, labels, _ = prepare_supervised_xy(df, ["num1", "num2", "city"], "target", "classification")
    cv = _safe_cv_splitter(y, "classification", requested_splits=5)
    assert cv.get_n_splits() == 2
    X_tr, X_te, y_tr, y_te = _safe_train_test_split(X, y, "classification", test_size=0.2, random_state=42)
    assert len(X_tr) + len(X_te) == len(X)
    res = improve_single_model("Logistic Regression", df, ["num1", "num2", "city"], "target", "classification")
    assert res["model_id"]


def test_13_regression_target_containing_invalid_strings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rng = np.random.default_rng(7)
    df = pd.DataFrame({
        "x1": rng.normal(0, 1, 30),
        "x2": rng.uniform(0, 10, 30),
        "y": [str(round(float(v), 3)) for v in rng.normal(100, 10, 30)],
    })
    df.loc[0, "y"] = "not_a_number"
    df.loc[5, "y"] = "N/A"
    X, y, labels, _ = prepare_supervised_xy(df, ["x1", "x2"], "y", "regression")
    assert labels is None
    assert len(X) == 28
    assert len(y) == 28
    assert np.all(np.isfinite(y))
    res = train_supervised("Ridge", df, ["x1", "x2"], "y", "regression")
    assert res["model_id"]

    tiny = df.iloc[:3].copy()
    with pytest.raises(ValueError):
        prepare_supervised_xy(tiny, ["x1", "x2"], "y", "regression")


def test_14_training_test_leakage_prevention():
    train_df = pd.DataFrame({
        "city": ["A"] * 8 + ["B"] * 2 + [f"C{i}" for i in range(10)],
        "num": np.arange(20, dtype=float),
    })
    test_df = pd.DataFrame({
        "city": ["B", "B", "B", "UNSEEN"],
        "num": [1.0, 2.0, 3.0, 4.0],
    })
    fe = DataLensFeatureEngineer(enable_engineering=True, high_card_threshold=5)
    fe.fit(train_df)
    out_test = fe.transform(test_df)
    # Must use training frequency for 'B' (2/20 = 0.1), NOT test frequency (3/4 = 0.75)
    assert np.allclose(out_test["city_freq"].iloc[:3].values, 0.1, atol=1e-6)
    assert float(out_test["city_freq"].iloc[3]) == 0.0


def test_15_mixed_invalid_and_missing_dates_in_feature_engineer():
    df_train = pd.DataFrame({
        "event_date": ["2025-01-15", "01/20/2025", "2025/02/10", "invalid_date", None, "2025-03-05", "2025-04-01", "2025-05-12"],
        "val": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0],
    })
    fe = DataLensFeatureEngineer(enable_engineering=True)
    fe.fit(df_train)
    assert "event_date" in fe.date_cols_
    out = fe.transform(df_train)
    assert "event_date_year" in out.columns
    assert int(out["event_date_year"].iloc[0]) == 2025
    # Invalid and missing dates fall back safely to 0
    assert int(out["event_date_year"].iloc[3]) == 0
    assert int(out["event_date_year"].iloc[4]) == 0
