import numpy as np
import pandas as pd
from typing import Any, Dict, List, Optional


def _transform_to_model_input(pipeline: Any, X_df: pd.DataFrame):
    """Applies all pre-model pipeline steps (feature_engineer, preprocessor, var_filter, power) without altering the fitted model."""
    Xt = X_df.copy()
    feat_names = list(X_df.columns)
    steps = list(getattr(pipeline, "steps", []))
    for step_name, step_obj in steps[:-1]:
        Xt = step_obj.transform(Xt)
        if hasattr(step_obj, "get_feature_names_out"):
            try:
                feat_names = [str(f).split("__")[-1] for f in step_obj.get_feature_names_out()]
            except Exception:
                pass
    if hasattr(Xt, "toarray"):
        Xt = Xt.toarray()
    Xt = np.asarray(Xt, dtype=float)
    if len(feat_names) != Xt.shape[1]:
        feat_names = [f"feature_{i}" for i in range(Xt.shape[1])]
    return Xt, feat_names, steps[-1][1] if steps else pipeline


def _select_shap_explainer(estimator: Any, X_bg: np.ndarray):
    import shap

    cls_name = type(estimator).__name__
    tree_types = (
        "RandomForestClassifier", "RandomForestRegressor",
        "ExtraTreesClassifier", "ExtraTreesRegressor",
        "GradientBoostingClassifier", "GradientBoostingRegressor",
        "HistGradientBoostingClassifier", "HistGradientBoostingRegressor",
        "DecisionTreeClassifier", "DecisionTreeRegressor",
        "XGBClassifier", "XGBRegressor",
        "LGBMClassifier", "LGBMRegressor",
        "CatBoostClassifier", "CatBoostRegressor",
    )
    linear_types = (
        "LogisticRegression", "LinearRegression", "Ridge", "Lasso",
        "ElasticNet", "BayesianRidge", "HuberRegressor", "QuantileRegressor",
    )

    if cls_name in tree_types:
        try:
            return shap.TreeExplainer(estimator), "TreeExplainer"
        except Exception:
            pass
    if cls_name in linear_types:
        try:
            return shap.LinearExplainer(estimator, X_bg), "LinearExplainer"
        except Exception:
            pass

    # Controlled fallback for other supervised estimators with predict_proba / predict
    if hasattr(estimator, "predict_proba"):
        bg = X_bg[: min(25, len(X_bg))]
        return shap.KernelExplainer(estimator.predict_proba, bg), "KernelExplainer"
    if hasattr(estimator, "predict"):
        bg = X_bg[: min(25, len(X_bg))]
        return shap.KernelExplainer(estimator.predict, bg), "KernelExplainer"
    return None, None


def _extract_shap_2d(shap_values: Any, class_idx: int = 1) -> np.ndarray:
    if isinstance(shap_values, list):
        idx = class_idx if class_idx < len(shap_values) else 0
        arr = np.asarray(shap_values[idx], dtype=float)
    else:
        arr = np.asarray(shap_values, dtype=float)
        if arr.ndim == 3:
            idx = class_idx if class_idx < arr.shape[2] else 0
            arr = arr[:, :, idx]
    return arr


def compute_global_shap(
    pipeline: Any,
    df_sample: pd.DataFrame,
    features: List[str],
    problem_type: str = "classification",
    max_samples: int = 80,
) -> Dict[str, Any]:
    """Computes global SHAP feature importance for the actual fitted pipeline."""
    if not hasattr(pipeline, "predict"):
        return {"supported": False, "reason": "SHAP is not supported for unsupervised/non-predictive models."}

    sample = df_sample[features].head(max_samples).copy()
    if len(sample) < 3:
        return {"supported": False, "reason": "Insufficient rows for global SHAP calculation."}

    Xt, feat_names, estimator = _transform_to_model_input(pipeline, sample)
    explainer, explainer_name = _select_shap_explainer(estimator, Xt)
    if explainer is None:
        return {"supported": False, "reason": f"SHAP explainer not supported for {type(estimator).__name__}."}

    try:
        raw_vals = explainer.shap_values(Xt)
        sv = _extract_shap_2d(raw_vals, class_idx=1)
        mean_abs = np.mean(np.abs(sv), axis=0)
        total = float(np.sum(mean_abs)) or 1.0

        ranked = sorted(
            [
                {
                    "feature": feat_names[i],
                    "importance": round(float(mean_abs[i]), 6),
                    "relative_pct": round(float(mean_abs[i] / total) * 100, 2),
                }
                for i in range(len(feat_names))
            ],
            key=lambda x: x["importance"],
            reverse=True,
        )
        return {
            "supported": True,
            "explainer": explainer_name,
            "problem_type": problem_type,
            "sample_count": int(len(sample)),
            "features": ranked[:20],
        }
    except Exception as exc:
        return {"supported": False, "reason": f"SHAP calculation unavailable: {str(exc)}"}


def compute_local_shap(
    pipeline: Any,
    df_bg: pd.DataFrame,
    row_dict: Dict[str, Any],
    features: List[str],
    problem_type: str = "classification",
) -> Dict[str, Any]:
    """Computes local SHAP contributions for a single prediction."""
    if not hasattr(pipeline, "predict"):
        return {"supported": False, "reason": "Local SHAP is not supported for non-predictive models."}

    bg_df = df_bg[features].head(40).copy()
    row_df = pd.DataFrame([{f: row_dict.get(f) for f in features}])
    Xt_bg, feat_names, estimator = _transform_to_model_input(pipeline, bg_df)
    Xt_row, _, _ = _transform_to_model_input(pipeline, row_df)

    explainer, explainer_name = _select_shap_explainer(estimator, Xt_bg)
    if explainer is None:
        return {"supported": False, "reason": f"SHAP explainer not supported for {type(estimator).__name__}."}

    try:
        pred = estimator.predict(Xt_row)[0]
        pred_val = pred.item() if hasattr(pred, "item") else pred
        class_idx = 1 if (problem_type == "classification" and hasattr(estimator, "classes_") and len(getattr(estimator, "classes_", [])) == 2) else 0
        raw_vals = explainer.shap_values(Xt_row)
        sv = _extract_shap_2d(raw_vals, class_idx=class_idx)[0]

        contributions = sorted(
            [
                {
                    "feature": feat_names[i],
                    "transformed_value": round(float(Xt_row[0, i]), 4),
                    "shap_value": round(float(sv[i]), 6),
                    "direction": "positive" if float(sv[i]) >= 0 else "negative",
                }
                for i in range(len(feat_names))
            ],
            key=lambda x: abs(x["shap_value"]),
            reverse=True,
        )
        return {
            "supported": True,
            "explainer": explainer_name,
            "problem_type": problem_type,
            "predicted_output": pred_val,
            "explained_class": str(getattr(estimator, "classes_", [pred_val])[class_idx]) if problem_type == "classification" and hasattr(estimator, "classes_") else None,
            "contributions": contributions[:15],
        }
    except Exception as exc:
        return {"supported": False, "reason": f"Local SHAP unavailable: {str(exc)}"}
