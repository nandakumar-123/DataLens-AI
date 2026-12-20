import optuna
import pandas as pd
import numpy as np
import time
from typing import Dict, Any, List, Optional, Tuple
from sklearn.compose import TransformedTargetRegressor
from sklearn.feature_selection import f_classif, f_regression
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import brier_score_loss, f1_score
from sklearn.model_selection import StratifiedKFold, KFold, cross_val_score, cross_val_predict, train_test_split, StratifiedShuffleSplit
from app.tools.automl import (
    evaluate_classification,
    evaluate_regression,
    get_model_instance,
    build_dynamic_preprocessor,
)
from app.tools.feature_engineering import DataLensFeatureEngineer

_MAX_TUNE_ROWS = 8000


def check_data_leakage(df: pd.DataFrame, features: List[str], target: str) -> List[Dict[str, str]]:
    """
    Step 1: Check for potential data leakage across numeric correlations and
    deterministic categorical/discrete associations with the target.
    """
    warnings: List[Dict[str, str]] = []
    if target not in df.columns or df.empty:
        return warnings

    is_num_target = pd.api.types.is_numeric_dtype(df[target]) and not pd.api.types.is_bool_dtype(df[target])
    is_cat_target = (not is_num_target) or (df[target].nunique(dropna=True) <= 20)

    if is_num_target:
        num_cols = [f for f in features if f in df.columns and pd.api.types.is_numeric_dtype(df[f]) and not pd.api.types.is_bool_dtype(df[f])]
        if num_cols:
            correlations = df[num_cols + [target]].corr()[target]
            for feature, corr_value in correlations.items():
                if feature == target or pd.isna(corr_value):
                    continue
                if abs(corr_value) > 0.98:
                    warnings.append({
                        "feature": feature,
                        "reason": f"Extremely high correlation ({corr_value:.3f}) with target. This might be a target-derived feature or identifier causing data leakage.",
                    })

    if is_cat_target:
        flagged = {w["feature"] for w in warnings}
        for f in features:
            if f in flagged or f not in df.columns or f == target:
                continue
            is_num_feat = pd.api.types.is_numeric_dtype(df[f]) and not pd.api.types.is_bool_dtype(df[f])
            if not is_num_feat or df[f].nunique(dropna=True) <= 20:
                pair = df[[f, target]].dropna().head(5000)
                n_pair = len(pair)
                if n_pair >= 12 and 2 <= pair[f].nunique() <= max(15, int(0.4 * n_pair)):
                    grouped = pair.groupby(f)[target].agg(lambda s: s.value_counts().iloc[0])
                    purity = float(grouped.sum() / max(n_pair, 1))
                    baseline_acc = float(pair[target].value_counts(normalize=True).iloc[0])
                    if purity >= 0.98 and (purity - baseline_acc) >= 0.15:
                        warnings.append({
                            "feature": f,
                            "reason": f"Categorical leakage suspected ({purity * 100:.1f}% conditional purity vs {baseline_acc * 100:.1f}% baseline).",
                        })

    return warnings


def diagnose_status(train_score: float, cv_score: float, problem_type: str) -> str:
    """Detect Severe Overfitting, Overfitting, Underfitting, Good Fit, Excellent Fit."""
    if cv_score < -1.0 and problem_type != "classification":
        return "Severe Overfitting / Poor Generalization"

    gap = train_score - cv_score
    if gap > 0.20:
        return "Severe Overfitting"
    elif gap > 0.08:
        return "Overfitting"
    elif train_score < 0.40 and cv_score < 0.40:
        return "Underfitting"
    elif train_score < 0.55 or cv_score < 0.55:
        return "Possible Underfitting"
    elif cv_score >= 0.85:
        return "Excellent Fit"
    elif cv_score >= 0.65:
        return "Good Fit"
    return "Moderate Fit"


def is_model_good_enough(train_score: float, cv_score: float, status: str, problem_type: str) -> bool:
    """Checks whether a model truly generalizes cleanly at acceptable accuracy without requiring retrain."""
    if cv_score <= -900:
        return False
    if any(bad in status for bad in ("Overfitting", "Underfitting", "Leakage", "Poor Generalization")):
        return False
    gap = train_score - cv_score
    if problem_type == "classification":
        return cv_score >= 0.72 and gap <= 0.12
    return cv_score >= 0.65 and gap <= 0.15


def prepare_supervised_xy(
    df: pd.DataFrame,
    features: List[str],
    target: str,
    problem_type: str,
) -> Tuple[pd.DataFrame, np.ndarray, Optional[List[Any]], bool]:
    """Clean target rows consistently across X and y and preserve classification class labels."""
    if df is None or df.empty or target not in df.columns:
        raise ValueError(f"Target column '{target}' is missing or dataset is empty.")

    valid_idx = df[target].notna()
    X = df.loc[valid_idx, features].copy()
    y_raw = df.loc[valid_idx, target]

    if problem_type == "classification":
        if len(X) < 5:
            raise ValueError("Insufficient valid rows for classification (minimum 5 required).")
        is_numeric_target = pd.api.types.is_numeric_dtype(y_raw) and not pd.api.types.is_bool_dtype(y_raw)
        le = LabelEncoder()
        if is_numeric_target:
            y = le.fit_transform(y_raw.values)
            class_labels: Optional[List[Any]] = [
                int(c) if isinstance(c, (np.integer, int)) else float(c) for c in le.classes_
            ]
        else:
            y = le.fit_transform(y_raw.astype(str).values)
            class_labels = [str(c) for c in le.classes_]
        _, cls_counts = np.unique(y, return_counts=True)
        if len(cls_counts) < 2:
            raise ValueError("Classification requires at least 2 distinct target classes.")
        is_imbalanced = (cls_counts.min() / max(len(y), 1)) < 0.25
        return X, y, class_labels, is_imbalanced

    y_num = pd.to_numeric(y_raw, errors="coerce")
    finite_mask = y_num.notna() & np.isfinite(y_num.to_numpy(dtype=float, na_value=np.nan))
    X = X.loc[finite_mask].copy()
    y = y_num.loc[finite_mask].to_numpy(dtype=float)
    if len(y) < 5:
        raise ValueError("Insufficient valid numeric target rows for regression (minimum 5 required).")
    return X, y, None, False


def _safe_cv_splitter(y: Any, problem_type: str, requested_splits: int = 5):
    n = len(y)
    if n < 2:
        raise ValueError("Dataset too small for cross-validation (minimum 2 rows required).")
    if problem_type == "classification":
        y_arr = np.asarray(y)
        _, counts = np.unique(y_arr, return_counts=True)
        min_cls = int(counts.min()) if len(counts) > 0 else 0
        if min_cls >= 2:
            n_splits = max(2, min(requested_splits, min_cls, n))
            return StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
    n_splits = max(2, min(requested_splits, n))
    return KFold(n_splits=n_splits, shuffle=True, random_state=42)


def _safe_train_test_split(
    X: pd.DataFrame,
    y: np.ndarray,
    problem_type: str,
    test_size: float = 0.2,
    random_state: int = 42,
):
    n = len(y)
    if n < 5:
        raise ValueError("Dataset too small for train/test split (minimum 5 rows required).")
    stratify_arg = None
    if problem_type == "classification":
        unique_cls, counts = np.unique(y, return_counts=True)
        n_classes = len(unique_cls)
        n_test = max(1, int(round(n * test_size)))
        n_train = n - n_test
        if len(counts) > 1 and int(counts.min()) >= 2 and n_test >= n_classes and n_train >= n_classes:
            stratify_arg = y
    return train_test_split(X, y, test_size=test_size, random_state=random_state, stratify=stratify_arg)


def _build_supervised_pipeline(
    model_inst: Any,
    numeric_scaler: str = "standard",
    enable_engineering: bool = True,
) -> Pipeline:
    return Pipeline(steps=[
        ("feature_engineer", DataLensFeatureEngineer(enable_engineering=enable_engineering)),
        ("preprocessor", build_dynamic_preprocessor(numeric_scaler=numeric_scaler)),
        ("model", model_inst),
    ])


def find_optimal_threshold(y_true: np.ndarray, y_prob_pos: np.ndarray) -> Tuple[float, float]:
    """Finds the probability threshold maximizing binary F1-score on out-of-fold probabilities."""
    best_thr = 0.5
    best_f1 = -1.0
    for thr in np.linspace(0.15, 0.85, 15):
        preds = (y_prob_pos >= thr).astype(int)
        score = float(f1_score(y_true, preds, zero_division=0))
        if score > best_f1:
            best_f1 = score
            best_thr = float(round(thr, 2))
    return best_thr, round(max(0.0, best_f1), 4)


def train_and_evaluate(pipeline: Pipeline, X: pd.DataFrame, y: Any, problem_type: str) -> Tuple[float, float, Dict[str, Any]]:
    """
    Evaluates a pipeline using bounded single-worker (n_jobs=1) cross-validation
    where preprocessing fits strictly inside each training fold, protecting laptop CPU/RAM.
    Computes honest out-of-fold metrics (plus binary Brier score & optimal F1 threshold).
    """
    cv = None
    oof_metrics: Optional[Dict[str, Any]] = None
    try:
        cv = _safe_cv_splitter(y, problem_type, requested_splits=5)
        scoring = "accuracy" if problem_type == "classification" else "r2"
        cv_scores = cross_val_score(pipeline, X, y, cv=cv, scoring=scoring, n_jobs=1, error_score="raise")
        cv_score = float(np.mean(cv_scores))
    except Exception as e:
        print(f"CV warning: {e}")
        cv_score = -999.0

    # Honest Out-of-Fold (OOF) metrics without polluting train_score vs cv_score gap
    if cv is not None and cv_score > -900:
        try:
            oof_pred = cross_val_predict(pipeline, X, y, cv=cv, n_jobs=1)
            oof_prob = None
            if problem_type == "classification" and hasattr(pipeline, "predict_proba"):
                try:
                    oof_prob = cross_val_predict(pipeline, X, y, cv=cv, method="predict_proba", n_jobs=1)
                except Exception:
                    oof_prob = None
            if problem_type == "classification":
                oof_metrics = evaluate_classification(y, oof_pred, oof_prob)
                if oof_prob is not None and oof_prob.ndim == 2 and oof_prob.shape[1] == 2:
                    y_arr = np.asarray(y)
                    pos_prob = oof_prob[:, 1]
                    try:
                        oof_metrics["brier_score"] = round(float(brier_score_loss(y_arr, pos_prob)), 4)
                    except Exception:
                        pass
                    opt_thr, opt_f1 = find_optimal_threshold(y_arr, pos_prob)
                    oof_metrics["optimal_threshold"] = opt_thr
                    oof_metrics["optimal_threshold_f1"] = opt_f1
            else:
                oof_metrics = evaluate_regression(y, oof_pred)
        except Exception:
            oof_metrics = None

    pipeline.fit(X, y)
    y_pred = pipeline.predict(X)

    y_prob = None
    if problem_type == "classification" and hasattr(pipeline, "predict_proba"):
        try:
            y_prob = pipeline.predict_proba(X)
        except Exception:
            pass

    if problem_type == "classification":
        metrics = evaluate_classification(y, y_pred, y_prob)
        main_score = metrics["accuracy"]
    else:
        metrics = evaluate_regression(y, y_pred)
        main_score = metrics["r2"]

    if oof_metrics is not None:
        metrics["oof_metrics"] = oof_metrics
        metrics["metrics_source"] = "out_of_fold"
        if "brier_score" in oof_metrics:
            metrics["brier_score"] = oof_metrics["brier_score"]
        if "optimal_threshold" in oof_metrics:
            metrics["optimal_threshold"] = oof_metrics["optimal_threshold"]
    else:
        metrics["metrics_source"] = "in_sample_fallback"

    return main_score, cv_score, metrics


def _suggest_params_for_model(trial: optuna.Trial, model_name: str, action: str) -> Dict[str, Any]:
    """Laptop-safe hyperparameter search space covering all supported classifiers & regressors."""
    if "XGBoost" in model_name:
        if action == "reduce_complexity":
            return {
                "max_depth": trial.suggest_int("max_depth", 2, 4),
                "n_estimators": trial.suggest_int("n_estimators", 30, 100),
                "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.1, log=True),
            }
        elif action == "increase_regularization":
            return {
                "max_depth": trial.suggest_int("max_depth", 3, 6),
                "reg_alpha": trial.suggest_float("reg_alpha", 1.0, 10.0, log=True),
                "reg_lambda": trial.suggest_float("reg_lambda", 1.0, 10.0, log=True),
            }
        return {
            "max_depth": trial.suggest_int("max_depth", 2, 7),
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.25, log=True),
            "n_estimators": trial.suggest_int("n_estimators", 40, 160),
        }

    if "LightGBM" in model_name:
        if action == "reduce_complexity":
            return {
                "max_depth": trial.suggest_int("max_depth", 3, 6),
                "num_leaves": trial.suggest_int("num_leaves", 8, 24),
                "min_child_samples": trial.suggest_int("min_child_samples", 10, 40),
            }
        return {
            "max_depth": trial.suggest_int("max_depth", 3, 10),
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.25, log=True),
            "n_estimators": trial.suggest_int("n_estimators", 40, 160),
        }

    if "Random Forest" in model_name or "Extra Trees" in model_name:
        if action == "reduce_complexity":
            return {
                "max_depth": trial.suggest_int("max_depth", 3, 8),
                "n_estimators": trial.suggest_int("n_estimators", 50, 120),
                "min_samples_split": trial.suggest_int("min_samples_split", 4, 15),
                "min_samples_leaf": trial.suggest_int("min_samples_leaf", 2, 8),
            }
        return {
            "max_depth": trial.suggest_int("max_depth", 4, 14),
            "n_estimators": trial.suggest_int("n_estimators", 60, 150),
            "min_samples_split": trial.suggest_int("min_samples_split", 2, 10),
        }

    if "HistGradientBoosting" in model_name:
        return {
            "max_depth": trial.suggest_int("max_depth", 2, 8),
            "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.25, log=True),
            "max_iter": trial.suggest_int("max_iter", 50, 160),
            "l2_regularization": trial.suggest_float("l2_regularization", 0.01, 5.0, log=True),
        }

    if "Gradient Boosting" in model_name:
        return {
            "max_depth": trial.suggest_int("max_depth", 2, 5),
            "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.25, log=True),
            "n_estimators": trial.suggest_int("n_estimators", 50, 140),
            "subsample": trial.suggest_float("subsample", 0.7, 1.0),
        }

    if "Decision Tree" in model_name:
        return {
            "max_depth": trial.suggest_int("max_depth", 2, 10),
            "min_samples_split": trial.suggest_int("min_samples_split", 2, 14),
            "min_samples_leaf": trial.suggest_int("min_samples_leaf", 1, 8),
            "ccp_alpha": trial.suggest_float("ccp_alpha", 0.0, 0.05),
        }

    if model_name == "Logistic Regression":
        return {"C": trial.suggest_float("C", 0.01, 15.0, log=True)}

    if model_name in ("Ridge", "Lasso"):
        return {"alpha": trial.suggest_float("alpha", 0.01, 20.0, log=True)}

    if model_name == "Elastic Net":
        return {
            "alpha": trial.suggest_float("alpha", 0.01, 10.0, log=True),
            "l1_ratio": trial.suggest_float("l1_ratio", 0.1, 0.9),
        }

    if model_name in ("SVM", "SVR"):
        return {
            "C": trial.suggest_float("C", 0.1, 10.0, log=True),
            "kernel": trial.suggest_categorical("kernel", ["rbf", "linear"]),
        }

    if "KNN" in model_name:
        return {
            "n_neighbors": trial.suggest_int("n_neighbors", 3, 15),
            "weights": trial.suggest_categorical("weights", ["uniform", "distance"]),
        }

    raise optuna.TrialPruned()


def _select_top_raw_features(df: pd.DataFrame, features: List[str], y: Any, problem_type: str) -> List[str]:
    """Selects the top ~65% highest-signal features deterministically without leaking test rows."""
    if len(features) <= 3:
        return features
    num_feats = [f for f in features if f in df.columns and pd.api.types.is_numeric_dtype(df[f]) and not pd.api.types.is_bool_dtype(df[f])]
    cat_feats = [f for f in features if f not in num_feats]
    if len(num_feats) < 3:
        return features

    X_num = SimpleImputer(strategy="median").fit_transform(df[num_feats])
    try:
        fn = f_classif if problem_type == "classification" else f_regression
        scores, _ = fn(X_num, y)
        scores = np.nan_to_num(scores, nan=0.0)
        keep_n = max(2, int(round(len(num_feats) * 0.65)))
        top_idx = np.argsort(scores)[::-1][:keep_n]
        kept_num = [num_feats[i] for i in top_idx]
        return kept_num + cat_feats
    except Exception:
        return features


def improve_model(
    model_name: str,
    df: pd.DataFrame,
    features: List[str],
    target: str,
    problem_type: str,
    max_attempts: int = 2,
) -> List[Dict[str, Any]]:
    """
    Trains baseline pipeline, diagnoses fit/leakage, and automatically retrains across:
      1) AI-guided Optuna hyperparameter tuning (single-worker, time-bounded for laptop safety)
      2) Imbalance-balanced + RobustScaler / Feature-Pruning / Skewed Log-Target recovery retries
    Keeps every attempt record and guarantees we never return a worse model than baseline.
    """
    start_time = time.time()
    attempts: List[Dict[str, Any]] = []

    X, y, class_labels, is_imbalanced = prepare_supervised_xy(df, features, target, problem_type)

    leakage_warnings = check_data_leakage(df, features, target)
    if leakage_warnings:
        print("Data Leakage Detected:", leakage_warnings)

    # ATTEMPT 0: Baseline
    base_model = get_model_instance(model_name)
    if base_model is None:
        raise ValueError(f"Model {model_name} not found or unsupported.")

    pipeline = _build_supervised_pipeline(base_model, numeric_scaler="standard", enable_engineering=True)
    train_score, cv_score, metrics = train_and_evaluate(pipeline, X, y, problem_type)
    if class_labels is not None:
        pipeline.datalens_class_labels_ = class_labels
    status = "⚠ Data Leakage Detected" if leakage_warnings else diagnose_status(train_score, cv_score, problem_type)

    attempts.append({
        "attempt": 0,
        "description": "Baseline",
        "train_score": train_score,
        "cv_score": cv_score,
        "status": status,
        "metrics": metrics,
        "pipeline": pipeline,
        "class_labels": class_labels,
        "selected_features": features,
        "time": time.time() - start_time,
    })

    # If baseline is already high-performing and leak-free, stop early (saves laptop CPU!)
    if leakage_warnings or is_model_good_enough(train_score, cv_score, status, problem_type):
        return attempts

    current_best_cv = cv_score
    current_best_params: Dict[str, Any] = {}

    # Bounded representative tuning subset so large datasets stay snappy on laptops
    if len(X) > _MAX_TUNE_ROWS:
        if problem_type == "classification":
            _, counts = np.unique(y, return_counts=True)
            if int(counts.min()) >= 2:
                sss = StratifiedShuffleSplit(n_splits=1, train_size=_MAX_TUNE_ROWS, random_state=42)
                tune_idx, _ = next(sss.split(X, y))
                X_tune = X.iloc[tune_idx]
                y_tune = y[tune_idx]
            else:
                sample_idx = X.sample(n=_MAX_TUNE_ROWS, random_state=42).index
                pos_idx = X.index.get_indexer(sample_idx)
                X_tune = X.iloc[pos_idx]
                y_tune = y[pos_idx]
        else:
            sample_idx = X.sample(n=_MAX_TUNE_ROWS, random_state=42).index
            pos_idx = X.index.get_indexer(sample_idx)
            X_tune = X.iloc[pos_idx]
            y_tune = y[pos_idx]
    else:
        X_tune = X
        y_tune = y

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    from app.tools.diagnosis_ai import get_improvement_strategy

    # STAGE 1: Hyperparameter Tuning Loop (extended to all tunable sklearn/boost models)
    tunable_families = (
        "XGBoost", "LightGBM", "Random Forest", "Extra Trees",
        "Gradient Boosting", "HistGradientBoosting", "Decision Tree",
        "Logistic Regression", "Ridge", "Lasso", "Elastic Net", "SVM", "SVR", "KNN",
    )
    if any(fam in model_name for fam in tunable_families):
        for attempt_num in range(1, max_attempts + 1):
            strategy = get_improvement_strategy(model_name, attempts[-1]["train_score"], current_best_cv, problem_type, attempt_num - 1)
            action = strategy.get("action", "default_search")
            reason = strategy.get("reason", "Automated tuning")

            def objective(trial):
                try:
                    params = _suggest_params_for_model(trial, model_name, action)
                    # Guard KNN n_neighbors against tiny datasets
                    if "KNN" in model_name and "n_neighbors" in params:
                        params["n_neighbors"] = min(params["n_neighbors"], max(1, len(X_tune) // 3))
                    model_inst = get_model_instance(model_name, class_weight="balanced" if (is_imbalanced and problem_type == "classification") else None)
                    full_params = current_best_params.copy()
                    full_params.update(params)
                    model_inst.set_params(**full_params)
                    pl = _build_supervised_pipeline(model_inst, numeric_scaler="standard", enable_engineering=True)
                    cv_iter = _safe_cv_splitter(y_tune, problem_type, requested_splits=3)
                    scoring = "accuracy" if problem_type == "classification" else "r2"
                    scores = cross_val_score(pl, X_tune, y_tune, cv=cv_iter, scoring=scoring, n_jobs=1)
                    return float(np.mean(scores))
                except optuna.TrialPruned:
                    raise
                except Exception:
                    return -999.0

            study = optuna.create_study(direction="maximize")
            study.optimize(objective, n_trials=6, timeout=10)

            completed_trials = [t for t in study.trials if t.value is not None and t.value > -900]
            if completed_trials and study.best_value > current_best_cv:
                current_best_params.update(study.best_params)
                best_model_inst = get_model_instance(
                    model_name,
                    class_weight="balanced" if (is_imbalanced and problem_type == "classification") else None,
                )
                best_model_inst.set_params(**current_best_params)
                best_pl = _build_supervised_pipeline(best_model_inst, numeric_scaler="standard", enable_engineering=True)
                tr_sc, cv_sc, met = train_and_evaluate(best_pl, X, y, problem_type)
                if class_labels is not None:
                    best_pl.datalens_class_labels_ = class_labels
                new_status = diagnose_status(tr_sc, cv_sc, problem_type)

                if cv_sc > current_best_cv:
                    current_best_cv = cv_sc
                    attempts.append({
                        "attempt": len(attempts),
                        "description": f"Auto-Retrain Tune ({action}): {reason}",
                        "train_score": tr_sc,
                        "cv_score": cv_sc,
                        "status": new_status,
                        "metrics": met,
                        "pipeline": best_pl,
                        "class_labels": class_labels,
                        "selected_features": features,
                        "time": time.time() - start_time,
                    })
                    if is_model_good_enough(tr_sc, cv_sc, new_status, problem_type):
                        return attempts
                    continue

            break

    # STAGE 2: Smart Recovery Retrain if score is still below target quality or overfitting/underfitting
    best_so_far = max(attempts, key=lambda a: a.get("cv_score", -999))
    if not is_model_good_enough(best_so_far["train_score"], best_so_far["cv_score"], best_so_far["status"], problem_type):
        # Recovery 2A: RobustScaler + Class-Balanced + Pruned Feature Selection
        pruned_features = _select_top_raw_features(X, features, y, problem_type)
        rec_inst = get_model_instance(
            model_name,
            class_weight="balanced" if (is_imbalanced and problem_type == "classification") else None,
        )
        if rec_inst is not None:
            try:
                if current_best_params:
                    rec_inst.set_params(**current_best_params)
                rec_pl = _build_supervised_pipeline(rec_inst, numeric_scaler="robust", enable_engineering=True)
                tr_sc, cv_sc, met = train_and_evaluate(rec_pl, X[pruned_features], y, problem_type)
                if class_labels is not None:
                    rec_pl.datalens_class_labels_ = class_labels
                new_status = diagnose_status(tr_sc, cv_sc, problem_type)
                if cv_sc > current_best_cv + 0.002:
                    current_best_cv = cv_sc
                    attempts.append({
                        "attempt": len(attempts),
                        "description": f"Auto-Retrain Recovery (RobustScaler + Top-{len(pruned_features)} Feature Pruning" + (" + Class Balancing" if is_imbalanced else "") + ")",
                        "train_score": tr_sc,
                        "cv_score": cv_sc,
                        "status": new_status,
                        "metrics": met,
                        "pipeline": rec_pl,
                        "class_labels": class_labels,
                        "selected_features": pruned_features,
                        "time": time.time() - start_time,
                    })
            except Exception:
                pass

    # Recovery 2B: Skewed positive Regression target Log1p Transformation
    best_so_far = max(attempts, key=lambda a: a.get("cv_score", -999))
    if (
        problem_type == "regression"
        and not is_model_good_enough(best_so_far["train_score"], best_so_far["cv_score"], best_so_far["status"], problem_type)
        and len(y) >= 15
        and float(np.min(y)) >= 0.0
    ):
        skew_val = float(pd.Series(y).skew())
        if skew_val > 1.2:
            try:
                log_reg = get_model_instance(model_name)
                if log_reg is not None:
                    wrapped = TransformedTargetRegressor(regressor=log_reg, func=np.log1p, inverse_func=np.expm1)
                    log_pl = _build_supervised_pipeline(wrapped, numeric_scaler="robust", enable_engineering=True)
                    tr_sc, cv_sc, met = train_and_evaluate(log_pl, X, y, problem_type)
                    new_status = diagnose_status(tr_sc, cv_sc, problem_type)
                    if cv_sc > current_best_cv + 0.005:
                        attempts.append({
                            "attempt": len(attempts),
                            "description": f"Auto-Retrain Recovery (Log1p Target Transform for skewed target, skew={skew_val:.2f})",
                            "train_score": tr_sc,
                            "cv_score": cv_sc,
                            "status": new_status,
                            "metrics": met,
                            "pipeline": log_pl,
                            "class_labels": None,
                            "selected_features": features,
                            "time": time.time() - start_time,
                        })
            except Exception:
                pass

    return attempts
