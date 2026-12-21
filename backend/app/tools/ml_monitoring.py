import math
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd
from scipy.stats import ks_2samp


def build_training_baseline(
    df: pd.DataFrame,
    features: List[str],
    problem_type: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Creates a compact statistical baseline snapshot of training features so live
    predictions and batch CSV scoring can detect out-of-range values and feature drift (PSI/KS).
    """
    sample = df[features].head(10000) if len(df) > 10000 else df[features]
    feature_profiles: Dict[str, Dict[str, Any]] = {}

    for col in features:
        if col not in sample.columns:
            continue
        col_str = str(col)
        series = sample[col]
        missing_rate = float(series.isna().mean())
        non_null = series.dropna()

        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            num = pd.to_numeric(non_null, errors="coerce").dropna()
            if len(num) == 0:
                feature_profiles[col_str] = {"type": "numeric", "missing_rate": missing_rate, "median": 0.0}
                continue

            q_vals = np.quantile(num.values, [0.0, 0.05, 0.25, 0.5, 0.75, 0.95, 1.0])
            # 10-bin histogram using unique quantile edges for PSI drift comparison
            raw_edges = np.quantile(num.values, np.linspace(0.0, 1.0, 11))
            edges = np.unique(raw_edges)
            if len(edges) >= 2:
                counts, _ = np.histogram(num.values, bins=edges)
                probs = ((counts + 0.5) / (counts.sum() + 0.5 * len(counts))).tolist()
            else:
                edges = np.array([float(num.min()), float(num.max()) + 1e-6])
                probs = [1.0]

            feature_profiles[col_str] = {
                "type": "numeric",
                "missing_rate": round(missing_rate, 4),
                "min": round(float(q_vals[0]), 6),
                "q05": round(float(q_vals[1]), 6),
                "q25": round(float(q_vals[2]), 6),
                "median": round(float(q_vals[3]), 6),
                "q75": round(float(q_vals[4]), 6),
                "q95": round(float(q_vals[5]), 6),
                "max": round(float(q_vals[6]), 6),
                "mean": round(float(num.mean()), 6),
                "std": round(float(num.std()) if len(num) > 1 else 0.0, 6),
                "hist_edges": [round(float(e), 6) for e in edges.tolist()],
                "hist_probs": [round(float(p), 6) for p in probs],
                "sample_values": [round(float(v), 6) for v in num.head(500).tolist()],
            }
        else:
            str_vals = non_null.astype(str)
            vc = str_vals.value_counts(normalize=True).head(25)
            mode_val = str(vc.index[0]) if not vc.empty else ""
            feature_profiles[col_str] = {
                "type": "categorical",
                "missing_rate": round(missing_rate, 4),
                "mode": mode_val,
                "known_categories": [str(k) for k in vc.index.tolist()],
                "category_probs": {str(k): round(float(v), 6) for k, v in vc.items()},
            }

    return {
        "rows_trained": int(len(df)),
        "problem_type": problem_type,
        "features": [str(f) for f in features],
        "feature_profiles": feature_profiles,
    }


def explain_single_prediction(
    pipeline: Any,
    input_df: pd.DataFrame,
    features: List[str],
    baseline: Optional[Dict[str, Any]],
    problem_type: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Model-agnostic fast local counterfactual explanation for a single prediction:
    replaces each feature one-by-one with its training median/mode and measures the
    prediction probability (or value) shift in milliseconds without extra libraries.
    """
    if not baseline or not features or input_df.empty:
        return []

    profiles = baseline.get("feature_profiles", {})
    row_dict = input_df.iloc[0].to_dict()

    try:
        use_proba = (problem_type == "classification") and hasattr(pipeline, "predict_proba")
        if use_proba:
            base_probs = pipeline.predict_proba(input_df)[0]
            target_idx = int(np.argmax(base_probs))
            base_score = float(base_probs[target_idx])
        elif hasattr(pipeline, "predict"):
            pred_val = pipeline.predict(input_df)[0]
            base_score = float(pred_val) if isinstance(pred_val, (int, float, np.number)) else 1.0
            target_idx = 0
        else:
            return []
    except Exception:
        return []

    contributions: List[Dict[str, Any]] = []
    for f in features[:30]:
        prof = profiles.get(str(f))
        if not prof or f not in row_dict:
            continue
        neutral_val = prof.get("median") if prof.get("type") == "numeric" else prof.get("mode", "")
        if neutral_val is None or row_dict[f] == neutral_val:
            continue

        perturbed = input_df.copy()
        try:
            # Cast column to object before replacing with baseline neutral_val so Pandas 3.x
            # strict dtypes (e.g. assigning string '2' or float 2.5 into int64) never crash.
            if perturbed[f].dtype != object and type(neutral_val) is not type(row_dict[f]):
                perturbed[f] = perturbed[f].astype(object)
            elif pd.api.types.is_integer_dtype(perturbed[f].dtype) and isinstance(neutral_val, (float, str)):
                perturbed[f] = perturbed[f].astype(object)
            perturbed.loc[perturbed.index[0], f] = neutral_val
            if use_proba:
                p_probs = pipeline.predict_proba(perturbed)[0]
                alt_score = float(p_probs[target_idx])
            else:
                alt_raw = pipeline.predict(perturbed)[0]
                alt_score = float(alt_raw) if isinstance(alt_raw, (int, float, np.number)) else base_score
            delta = base_score - alt_score
        except Exception:
            continue

        contributions.append({
            "feature": str(f),
            "input_value": row_dict[f].item() if hasattr(row_dict[f], "item") else row_dict[f],
            "baseline_value": neutral_val,
            "impact": round(float(delta), 4),
            "direction": "increases" if delta > 1e-6 else ("decreases" if delta < -1e-6 else "neutral"),
        })

    contributions.sort(key=lambda c: abs(c["impact"]), reverse=True)
    return contributions[:8]


def check_single_input_drift(
    features_input: Dict[str, Any],
    baseline: Optional[Dict[str, Any]],
    probability: Optional[float] = None,
) -> Dict[str, Any]:
    """Detects out-of-range inputs, unseen categories, and low prediction confidence."""
    alerts: List[Dict[str, str]] = []
    if not baseline:
        return {"status": "no_baseline", "alerts": []}

    profiles = baseline.get("feature_profiles", {})
    for col, raw_val in features_input.items():
        prof = profiles.get(str(col))
        if not prof or raw_val is None or raw_val == "":
            continue

        if prof.get("type") == "numeric":
            try:
                val = float(raw_val)
            except (TypeError, ValueError):
                alerts.append({
                    "feature": str(col),
                    "severity": "high",
                    "message": f"Expected numeric value for '{col}', got '{raw_val}'.",
                })
                continue
            fmin, fmax = prof.get("min"), prof.get("max")
            q05, q95 = prof.get("q05"), prof.get("q95")
            if fmin is not None and fmax is not None and (val < fmin or val > fmax):
                alerts.append({
                    "feature": str(col),
                    "severity": "high",
                    "message": f"'{col}={val}' is outside training range [{fmin:.2f}, {fmax:.2f}].",
                })
            elif q05 is not None and q95 is not None and (val < q05 or val > q95):
                alerts.append({
                    "feature": str(col),
                    "severity": "medium",
                    "message": f"'{col}={val}' lies in extreme training tail (<{q05:.2f} or >{q95:.2f}).",
                })
        else:
            known = set(prof.get("known_categories", []))
            if known and str(raw_val) not in known:
                alerts.append({
                    "feature": str(col),
                    "severity": "medium",
                    "message": f"Unseen category '{raw_val}' in '{col}' (not in top training values).",
                })

    if probability is not None and probability < 0.60:
        alerts.append({
            "feature": "__prediction__",
            "severity": "medium",
            "message": f"Low prediction confidence ({probability * 100:.1f}%). Treat result with caution.",
        })

    return {
        "status": "warning" if alerts else "normal",
        "alert_count": len(alerts),
        "alerts": alerts,
    }


def _compute_psi(expected_probs: List[float], actual_probs: List[float]) -> float:
    eps = 1e-4
    psi = 0.0
    for e, a in zip(expected_probs, actual_probs):
        e_safe = max(float(e), eps)
        a_safe = max(float(a), eps)
        psi += (a_safe - e_safe) * math.log(a_safe / e_safe)
    return float(max(0.0, psi))


def compute_batch_drift(batch_df: pd.DataFrame, baseline: Dict[str, Any]) -> Dict[str, Any]:
    """
    Computes PSI (Population Stability Index) and two-sample KS tests across
    all shared model features between training baseline and new batch CSV rows.
    """
    profiles = baseline.get("feature_profiles", {})
    feature_reports: List[Dict[str, Any]] = []
    max_psi = 0.0
    drifted_features: List[str] = []

    scan_df = batch_df.head(10000) if len(batch_df) > 10000 else batch_df

    for feat, prof in profiles.items():
        if feat not in scan_df.columns:
            feature_reports.append({
                "feature": feat,
                "status": "Missing Column",
                "psi": None,
                "ks_p_value": None,
                "unseen_rate": None,
            })
            continue

        series = scan_df[feat].dropna()
        if len(series) == 0:
            continue

        if prof.get("type") == "numeric":
            num = pd.to_numeric(series, errors="coerce").dropna()
            if len(num) == 0:
                continue
            edges = np.array(prof.get("hist_edges", []), dtype=float)
            exp_probs = prof.get("hist_probs", [])
            if len(edges) >= 2 and len(exp_probs) == len(edges) - 1:
                counts, _ = np.histogram(np.clip(num.values, edges[0], edges[-1]), bins=edges)
                act_probs = ((counts + 0.5) / (counts.sum() + 0.5 * len(counts))).tolist()
                psi = _compute_psi(exp_probs, act_probs)
            else:
                psi = 0.0

            ks_p = None
            train_sample = prof.get("sample_values", [])
            if len(train_sample) >= 5 and len(num) >= 5:
                _, p_val = ks_2samp(train_sample, num.head(500).values)
                ks_p = round(float(p_val), 4)

            status = "Significant Drift" if psi >= 0.25 else ("Moderate Drift" if psi >= 0.10 else "Stable")
            if status != "Stable":
                drifted_features.append(feat)
            max_psi = max(max_psi, psi)
            feature_reports.append({
                "feature": feat,
                "type": "numeric",
                "status": status,
                "psi": round(psi, 4),
                "ks_p_value": ks_p,
                "batch_mean": round(float(num.mean()), 4),
                "train_mean": prof.get("mean"),
            })
        else:
            known_probs: Dict[str, float] = prof.get("category_probs", {})
            str_vals = series.astype(str)
            unseen_rate = float((~str_vals.isin(set(known_probs.keys()))).mean())
            exp_list = []
            act_list = []
            act_vc = str_vals.value_counts(normalize=True).to_dict()
            keys = list(known_probs.keys())[:20]
            for k in keys:
                exp_list.append(known_probs.get(k, 1e-4))
                act_list.append(float(act_vc.get(k, 1e-4)))
            # Bucket for unseen categories
            exp_list.append(1e-4)
            act_list.append(max(unseen_rate, 1e-4))
            psi = _compute_psi(exp_list, act_list) if exp_list else 0.0
            status = "Significant Drift" if (psi >= 0.25 or unseen_rate > 0.20) else ("Moderate Drift" if (psi >= 0.10 or unseen_rate > 0.05) else "Stable")
            if status != "Stable":
                drifted_features.append(feat)
            max_psi = max(max_psi, psi)
            feature_reports.append({
                "feature": feat,
                "type": "categorical",
                "status": status,
                "psi": round(psi, 4),
                "ks_p_value": None,
                "unseen_rate": round(unseen_rate, 4),
            })

    overall = "Significant Drift" if max_psi >= 0.25 else ("Moderate Drift" if drifted_features else "Stable")
    return {
        "overall_status": overall,
        "max_psi": round(max_psi, 4),
        "drifted_features": drifted_features,
        "rows_evaluated": int(len(scan_df)),
        "feature_reports": feature_reports,
    }
