import warnings
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

_MAX_SCAN_ROWS = 10000


def _sample_df(df: pd.DataFrame, max_rows: int = _MAX_SCAN_ROWS) -> pd.DataFrame:
    if len(df) <= max_rows:
        return df.copy()
    return df.sample(n=max_rows, random_state=42)


def discover_multivariate_anomalies(df: pd.DataFrame, top_k: int = 10) -> Dict[str, Any]:
    """
    Detects multivariate anomalous rows using a bounded Isolation Forest scan (n_jobs=1)
    and computes per-row column z-deviations so each anomaly includes concrete reasons.
    """
    if df.empty or len(df) < 8:
        return {
            "rows_scanned": int(len(df)),
            "total_flagged": 0,
            "anomaly_rate_pct": 0.0,
            "features_used": [],
            "top_anomalies": [],
        }

    scan_df = _sample_df(df)
    num_cols = [
        str(c) for c in scan_df.select_dtypes(include="number").columns
        if not pd.api.types.is_bool_dtype(scan_df[c]) and scan_df[c].nunique(dropna=True) > 1
    ]

    if not num_cols:
        return {
            "rows_scanned": int(len(scan_df)),
            "total_flagged": 0,
            "anomaly_rate_pct": 0.0,
            "features_used": [],
            "top_anomalies": [],
        }

    features = num_cols[:20]
    X_raw = scan_df[features].apply(pd.to_numeric, errors="coerce")
    imputer = SimpleImputer(strategy="median")
    X_imp = imputer.fit_transform(X_raw)
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_imp)

    iso = IsolationForest(
        n_estimators=75,
        contamination="auto",
        random_state=42,
        n_jobs=1,
    )
    preds = iso.fit_predict(X_scaled)
    scores = iso.decision_function(X_scaled)

    flagged_positions = np.where(preds == -1)[0]
    sorted_positions = flagged_positions[np.argsort(scores[flagged_positions])]

    top_anomalies: List[Dict[str, Any]] = []
    for pos in sorted_positions[:top_k]:
        orig_idx = scan_df.index[pos]
        z_vec = X_scaled[pos]
        top_feat_order = np.argsort(np.abs(z_vec))[::-1][:3]
        reasons = []
        row_snapshot = {}
        for f_idx in top_feat_order:
            col_name = features[f_idx]
            z_val = float(z_vec[f_idx])
            raw_val = scan_df.iloc[pos][col_name]
            val_fmt = None if pd.isna(raw_val) else round(float(raw_val), 3)
            row_snapshot[col_name] = val_fmt
            if abs(z_val) >= 1.2:
                direction = "above" if z_val > 0 else "below"
                reasons.append(f"{col_name}={val_fmt} ({abs(z_val):.1f}σ {direction} average)")
        if not reasons:
            reasons.append("Unusual multivariate feature combination across dimensions")

        top_anomalies.append({
            "row_index": int(orig_idx) if isinstance(orig_idx, (int, np.integer)) else str(orig_idx),
            "anomaly_score": round(float(scores[pos]), 4),
            "severity": "High" if float(scores[pos]) < -0.10 else "Moderate",
            "reasons": reasons,
            "values": row_snapshot,
        })

    total_flagged = int(len(flagged_positions))
    return {
        "rows_scanned": int(len(scan_df)),
        "total_flagged": total_flagged,
        "anomaly_rate_pct": round((total_flagged / max(len(scan_df), 1)) * 100, 2),
        "features_used": features,
        "top_anomalies": top_anomalies,
    }


def discover_subgroup_patterns(
    df: pd.DataFrame,
    target_col: Optional[str] = None,
    max_rules: int = 5,
) -> List[Dict[str, Any]]:
    """
    Finds high-contrast data segments using a shallow bounded Decision Tree (max_depth=3)
    so every discovered pattern rule is backed by exact row support and target lift.
    """
    if df.empty or len(df) < 16 or len(df.columns) < 2:
        return []

    scan_df = _sample_df(df, max_rows=8000)

    # Pick a sensible outcome column automatically if none supplied
    chosen_target = target_col if target_col in scan_df.columns else None
    if chosen_target is None:
        # Prefer low-cardinality binary/categorical outcome, then numeric non-ID column
        candidates = []
        for col in scan_df.columns:
            nunique = scan_df[col].nunique(dropna=True)
            cl = str(col).lower()
            if any(k in cl for k in ("id", "uuid", "key", "date", "time")):
                continue
            if 2 <= nunique <= 5:
                candidates.append((0, str(col)))
            elif pd.api.types.is_numeric_dtype(scan_df[col]) and not pd.api.types.is_bool_dtype(scan_df[col]) and nunique > 5:
                candidates.append((1, str(col)))
        if not candidates:
            return []
        candidates.sort(key=lambda x: x[0])
        # Pick the last outcome-like candidate (usually target sits near end) or first binary
        binary_cands = [c[1] for c in candidates if c[0] == 0]
        chosen_target = binary_cands[-1] if binary_cands else candidates[-1][1]

    work = scan_df.dropna(subset=[chosen_target]).copy()
    if len(work) < 16:
        return []

    y_series = work[chosen_target]
    is_classification = (not pd.api.types.is_numeric_dtype(y_series)) or (y_series.nunique() <= 6)

    feature_cols = [c for c in work.columns if c != chosen_target][:15]
    if not feature_cols:
        return []

    X_encoded_parts = []
    for col in feature_cols:
        if pd.api.types.is_numeric_dtype(work[col]) and not pd.api.types.is_bool_dtype(work[col]):
            col_num = pd.to_numeric(work[col], errors="coerce")
            med = col_num.median()
            X_encoded_parts.append(col_num.fillna(0.0 if pd.isna(med) else med).to_frame(str(col)))
        elif work[col].nunique(dropna=True) <= 8:
            dummies = pd.get_dummies(work[col].fillna("Missing").astype(str), prefix=str(col), drop_first=False, dtype=float)
            X_encoded_parts.append(dummies.iloc[:, :6])

    if not X_encoded_parts:
        return []

    X = pd.concat(X_encoded_parts, axis=1)
    if X.shape[1] == 0:
        return []
    feat_names = X.columns.tolist()

    min_leaf = max(5, int(0.05 * len(work)))
    if is_classification:
        # Target focus value: minority/positive class or most interesting non-majority class
        vc = y_series.value_counts()
        if len(vc) < 2:
            return []
        focus_class = vc.index[-1]  # minority / event class
        y_bin = (y_series == focus_class).astype(int).values
        baseline = float(np.mean(y_bin))
        tree = DecisionTreeClassifier(max_depth=3, min_samples_leaf=min_leaf, random_state=42)
        tree.fit(X.values, y_bin)
        unit_label = f"P({chosen_target}={focus_class})"
    else:
        y_num = pd.to_numeric(y_series, errors="coerce").fillna(0.0).values
        baseline = float(np.mean(y_num))
        tree = DecisionTreeRegressor(max_depth=3, min_samples_leaf=min_leaf, random_state=42)
        tree.fit(X.values, y_num)
        unit_label = f"avg({chosen_target})"

    tree_ = tree.tree_
    rules: List[Dict[str, Any]] = []

    def _recurse(node_id: int, path: List[str]):
        if tree_.feature[node_id] == -2:  # leaf
            samples = int(tree_.n_node_samples[node_id])
            if is_classification:
                counts = tree_.value[node_id][0]
                leaf_val = float(counts[1] / max(np.sum(counts), 1)) if len(counts) > 1 else baseline
            else:
                leaf_val = float(tree_.value[node_id][0][0])

            diff = leaf_val - baseline
            rel_diff = abs(diff) / (abs(baseline) + 1e-6)
            if path and samples >= min_leaf and rel_diff >= 0.15:
                condition = " AND ".join(path)
                if is_classification:
                    summary = (
                        f"When {condition}: {chosen_target}={focus_class} occurs {leaf_val * 100:.1f}% "
                        f"(vs {baseline * 100:.1f}% overall, {samples} rows)"
                    )
                else:
                    summary = (
                        f"When {condition}: {unit_label}={leaf_val:.2f} "
                        f"(vs {baseline:.2f} overall, {samples} rows)"
                    )
                rules.append({
                    "target": str(chosen_target),
                    "metric": unit_label,
                    "condition": condition,
                    "support_rows": samples,
                    "segment_value": round(leaf_val, 4),
                    "baseline_value": round(baseline, 4),
                    "lift": round(leaf_val / baseline, 2) if abs(baseline) > 1e-6 else None,
                    "contrast_score": round(rel_diff * np.log1p(samples), 3),
                    "summary": summary,
                })
            return

        fname = feat_names[tree_.feature[node_id]]
        thresh = float(tree_.threshold[node_id])
        _recurse(tree_.children_left[node_id], path + [f"{fname} <= {thresh:.2f}"])
        _recurse(tree_.children_right[node_id], path + [f"{fname} > {thresh:.2f}"])

    _recurse(0, [])
    rules.sort(key=lambda r: r["contrast_score"], reverse=True)
    return rules[:max_rules]


def discover_time_trends(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    Detects monotonic trends and sudden period spikes when a date/datetime column is present.
    """
    if df.empty or len(df) < 10:
        return []

    scan_df = _sample_df(df, max_rows=10000)
    date_col = None
    for col in scan_df.columns:
        cl = str(col).lower()
        if pd.api.types.is_datetime64_any_dtype(scan_df[col]) or any(k in cl for k in ("date", "time", "timestamp")):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                try:
                    parsed = pd.to_datetime(scan_df[col], errors="coerce", format="mixed")
                except TypeError:
                    parsed = pd.to_datetime(scan_df[col], errors="coerce")
            if parsed.notna().mean() >= 0.8:
                date_col = col
                scan_df = scan_df.copy()
                scan_df["__dt_parsed"] = parsed
                break

    if date_col is None:
        return []

    scan_df = scan_df.dropna(subset=["__dt_parsed"]).sort_values("__dt_parsed")
    if len(scan_df) < 10:
        return []

    num_cols = [
        str(c) for c in scan_df.select_dtypes(include="number").columns
        if not pd.api.types.is_bool_dtype(scan_df[c]) and c != "__dt_parsed" and scan_df[c].nunique() > 3
    ][:3]

    trends: List[Dict[str, Any]] = []
    time_ord = np.arange(len(scan_df), dtype=float)
    for col in num_cols:
        series = pd.to_numeric(scan_df[col], errors="coerce")
        valid = series.notna()
        if valid.sum() < 10:
            continue
        rho, p_val = spearmanr(time_ord[valid], series[valid].values)
        if pd.isna(rho):
            continue
        direction = "increasing" if rho > 0.25 and p_val < 0.05 else ("decreasing" if rho < -0.25 and p_val < 0.05 else "stable")
        s_vals = series[valid]
        mean_v, std_v = float(s_vals.mean()), float(s_vals.std())
        spike_count = int(((s_vals - mean_v).abs() > 2.5 * std_v).sum()) if std_v > 0 else 0
        trends.append({
            "date_column": str(date_col),
            "metric": col,
            "direction": direction,
            "spearman_rho": round(float(rho), 3),
            "p_value": round(float(p_val), 4),
            "spike_periods_count": spike_count,
        })
    return trends


def discover_anomalies_and_patterns(df: pd.DataFrame, target_col: Optional[str] = None) -> Dict[str, Any]:
    """
    Runs multivariate anomaly scanning, decision-tree subgroup rule discovery,
    and time-series trend checks safely and deterministically.
    """
    return {
        "multivariate_anomalies": discover_multivariate_anomalies(df),
        "pattern_rules": discover_subgroup_patterns(df, target_col=target_col),
        "time_trends": discover_time_trends(df),
    }
