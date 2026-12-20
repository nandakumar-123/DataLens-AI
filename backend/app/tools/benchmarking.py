import os
import json
import time
import hashlib
import platform
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import sklearn
from sklearn.datasets import load_iris, load_breast_cancer, load_diabetes
from sklearn.model_selection import StratifiedKFold, KFold, cross_validate, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score, f1_score, roc_auc_score, confusion_matrix,
    mean_absolute_error, mean_squared_error, r2_score,
)

from app.tools.automl import build_dynamic_preprocessor, get_model_instance
from app.tools.feature_engineering import DataLensFeatureEngineer

BENCHMARK_HISTORY_PATH = os.path.join("benchmarks", "benchmark_history.json")


def list_golden_datasets() -> List[Dict[str, Any]]:
    return [
        {
            "id": "iris",
            "name": "Iris (Multiclass)",
            "problem_type": "classification",
            "rows": 150,
            "features": 4,
            "target": "species",
            "source": "sklearn.datasets.load_iris",
        },
        {
            "id": "breast_cancer",
            "name": "Breast Cancer Wisconsin (Binary)",
            "problem_type": "classification",
            "rows": 569,
            "features": 30,
            "target": "diagnosis",
            "source": "sklearn.datasets.load_breast_cancer",
        },
        {
            "id": "diabetes",
            "name": "Diabetes (Regression)",
            "problem_type": "regression",
            "rows": 442,
            "features": 10,
            "target": "progression",
            "source": "sklearn.datasets.load_diabetes",
        },
    ]


def _load_golden_dataset(dataset_id: str):
    if dataset_id == "iris":
        ds = load_iris(as_frame=True)
        df = ds.frame.copy()
        target = "target"
        problem_type = "classification"
    elif dataset_id == "breast_cancer":
        ds = load_breast_cancer(as_frame=True)
        df = ds.frame.copy()
        target = "target"
        problem_type = "classification"
    elif dataset_id == "diabetes":
        ds = load_diabetes(as_frame=True)
        df = ds.frame.copy()
        target = "target"
        problem_type = "regression"
    else:
        raise ValueError(f"Unknown golden dataset: {dataset_id}")

    features = [c for c in df.columns if c != target]
    dataset_hash = hashlib.sha256(pd.util.hash_pandas_object(df, index=True).values.tobytes()).hexdigest()
    return df, features, target, problem_type, dataset_hash


def run_golden_benchmark(
    dataset_id: str,
    algorithms: Optional[List[str]] = None,
    cv_folds: int = 5,
    random_seed: int = 42,
    test_size: float = 0.2,
) -> Dict[str, Any]:
    """Runs a reproducible, leak-free benchmark on a bundled golden dataset."""
    df, features, target, problem_type, dataset_hash = _load_golden_dataset(dataset_id)
    if not algorithms:
        algorithms = (
            ["Logistic Regression", "Random Forest", "HistGradientBoosting"]
            if problem_type == "classification"
            else ["Ridge", "Random Forest Regressor", "HistGradientBoosting Regressor"]
        )

    X = df[features]
    y = df[target]
    stratify = y if problem_type == "classification" else None
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=test_size, random_state=random_seed, stratify=stratify
    )

    cv = (
        StratifiedKFold(n_splits=cv_folds, shuffle=True, random_state=random_seed)
        if problem_type == "classification"
        else KFold(n_splits=cv_folds, shuffle=True, random_state=random_seed)
    )
    scoring = "f1_weighted" if problem_type == "classification" else "r2"

    results: List[Dict[str, Any]] = []
    for algo in algorithms:
        try:
            est = get_model_instance(algo, random_state=random_seed)
            pipe = Pipeline([
                ("feature_engineer", DataLensFeatureEngineer(enable_engineering=False)),
                ("preprocessor", build_dynamic_preprocessor("robust")),
                ("model", est),
            ])
            t0 = time.perf_counter()
            cv_res = cross_validate(pipe, X_train, y_train, cv=cv, scoring=scoring, return_train_score=True, n_jobs=1)
            pipe.fit(X_train, y_train)
            train_sec = round(time.perf_counter() - t0, 4)

            t1 = time.perf_counter()
            y_pred = pipe.predict(X_test)
            pred_sec = round(time.perf_counter() - t1, 4)

            cv_mean = round(float(np.mean(cv_res["test_score"])), 4)
            cv_std = round(float(np.std(cv_res["test_score"])), 4)
            train_mean = round(float(np.mean(cv_res["train_score"])), 4)
            gap = round(abs(train_mean - cv_mean), 4)

            if problem_type == "classification":
                metrics: Dict[str, Any] = {
                    "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
                    "precision": round(float(precision_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
                    "recall": round(float(recall_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
                    "f1": round(float(f1_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
                    "confusion_matrix": confusion_matrix(y_test, y_pred).tolist(),
                }
                if hasattr(pipe, "predict_proba"):
                    try:
                        probs = pipe.predict_proba(X_test)
                        if probs.shape[1] == 2:
                            metrics["roc_auc"] = round(float(roc_auc_score(y_test, probs[:, 1])), 4)
                        else:
                            metrics["roc_auc"] = round(float(roc_auc_score(y_test, probs, multi_class="ovr")), 4)
                    except Exception:
                        pass
                test_score = metrics["f1"]
            else:
                mse = float(mean_squared_error(y_test, y_pred))
                metrics = {
                    "mae": round(float(mean_absolute_error(y_test, y_pred)), 4),
                    "mse": round(mse, 4),
                    "rmse": round(float(np.sqrt(mse)), 4),
                    "r2": round(float(r2_score(y_test, y_pred)), 4),
                }
                test_score = metrics["r2"]

            results.append({
                "algorithm": algo,
                "status": "completed",
                "cv_mean": cv_mean,
                "cv_std": cv_std,
                "train_mean": train_mean,
                "overfitting_gap": gap,
                "test_score": test_score,
                "metrics": metrics,
                "train_duration_sec": train_sec,
                "predict_duration_sec": pred_sec,
            })
        except Exception as exc:
            results.append({"algorithm": algo, "status": "failed", "error": str(exc)})

    record = {
        "benchmark_id": hashlib.sha256(f"{dataset_id}:{time.time()}".encode()).hexdigest()[:12],
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dataset": dataset_id,
        "dataset_hash": dataset_hash,
        "problem_type": problem_type,
        "target": target,
        "cv_folds": cv_folds,
        "random_seed": random_seed,
        "test_size": test_size,
        "software_versions": {
            "python": platform.python_version(),
            "scikit_learn": sklearn.__version__,
            "pandas": pd.__version__,
            "numpy": np.__version__,
        },
        "results": results,
    }

    os.makedirs(os.path.dirname(BENCHMARK_HISTORY_PATH), exist_ok=True)
    history = load_benchmark_history()
    history.insert(0, record)
    with open(BENCHMARK_HISTORY_PATH, "w", encoding="utf-8") as f:
        json.dump(history[:50], f, indent=2)

    return record


def load_benchmark_history() -> List[Dict[str, Any]]:
    if not os.path.exists(BENCHMARK_HISTORY_PATH):
        return []
    try:
        with open(BENCHMARK_HISTORY_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []
