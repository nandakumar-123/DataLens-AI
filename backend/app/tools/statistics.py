import pandas as pd
import numpy as np
from scipy import stats
from typing import Dict, Any, List, Optional

MAX_STATS_SAMPLE_ROWS = 25000
MIN_GROUP_SIZE = 5
MIN_CORR_OVERLAP = 10


def _clean_numeric_series(series: pd.Series) -> pd.Series:
    """Coerces a series to numeric and removes NaN and +/-inf values safely."""
    s = pd.to_numeric(series, errors="coerce")
    return s.replace([np.inf, -np.inf], np.nan).dropna()


def apply_benjamini_hochberg(tests: List[Dict[str, Any]], alpha: float = 0.05) -> List[Dict[str, Any]]:
    """
    Applies Benjamini-Hochberg FDR correction across hypothesis tests while
    preserving original p_value and safely handling NaN/invalid p-values.
    """
    if not tests:
        return []

    valid_items: List[tuple] = []
    for idx, t in enumerate(tests):
        p = t.get("p_value")
        try:
            p_val = float(p)
        except (TypeError, ValueError):
            p_val = float("nan")

        t["fdr_method"] = "benjamini_hochberg"
        t["significance_level"] = float(alpha)

        if np.isfinite(p_val) and 0.0 <= p_val <= 1.0:
            t["p_value"] = p_val
            t["raw_significant"] = bool(p_val < alpha)
            valid_items.append((idx, p_val))
        else:
            t["p_value"] = None if not np.isfinite(p_val) else p_val
            t["raw_significant"] = False
            t["adjusted_p_value"] = None
            t["adjusted_significant"] = False
            t["significant"] = False

    m = len(valid_items)
    if m > 0:
        valid_items.sort(key=lambda x: x[1])
        raw_bh = [p_val * m / (rank + 1) for rank, (_, p_val) in enumerate(valid_items)]
        adj = [0.0] * m
        running_min = 1.0
        for rank in range(m - 1, -1, -1):
            running_min = min(running_min, raw_bh[rank])
            adj[rank] = max(0.0, min(1.0, running_min))

        for rank, (orig_idx, _) in enumerate(valid_items):
            adj_p = float(adj[rank])
            tests[orig_idx]["adjusted_p_value"] = adj_p
            is_sig = bool(adj_p < alpha)
            tests[orig_idx]["adjusted_significant"] = is_sig
            tests[orig_idx]["significant"] = is_sig

    return tests


def _cohens_d_label(d_abs: float) -> str:
    if d_abs < 0.2:
        return "negligible"
    if d_abs < 0.5:
        return "small"
    if d_abs < 0.8:
        return "medium"
    return "large"


def _cramers_v_label(v: float) -> str:
    if v < 0.1:
        return "negligible"
    if v < 0.3:
        return "small"
    if v < 0.5:
        return "medium"
    return "large"


def run_chi_square_test(
    s1: pd.Series,
    s2: pd.Series,
    cat1: str,
    cat2: str,
    alpha: float = 0.05,
) -> Optional[Dict[str, Any]]:
    """
    Runs Chi-square test of independence with expected-frequency validation
    (Cochran's rule: cells with expected frequency < 5), Cramér's V effect size,
    and automatic Fisher's exact test fallback for sparse 2x2 tables.
    """
    contingency = pd.crosstab(s1, s2)
    if (
        contingency.empty
        or contingency.shape[0] < 2
        or contingency.shape[1] < 2
        or (contingency.sum(axis=1) == 0).any()
        or (contingency.sum(axis=0) == 0).any()
    ):
        return None

    try:
        stat, p, dof, expected = stats.chi2_contingency(contingency)
    except Exception:
        return None

    if not np.isfinite(p) or not np.isfinite(stat):
        return None

    total_cells = int(expected.size)
    low_cells = int((expected < 5.0).sum())
    min_expected = float(expected.min()) if total_cells > 0 else 0.0
    assumption_questionable = low_cells > 0 or min_expected < 5.0
    n_total = float(contingency.to_numpy().sum())
    min_dim = max(1, min(contingency.shape[0], contingency.shape[1]) - 1)
    cramers_v = float(np.sqrt(max(0.0, float(stat)) / max(1e-12, n_total * min_dim)))

    fisher_p: Optional[float] = None
    test_used = "chi2"
    warning_msg: Optional[str] = None
    if assumption_questionable:
        warning_msg = (
            f"Questionable Chi-square assumption: {low_cells}/{total_cells} cells have "
            f"expected frequency < 5 (min expected = {min_expected:.2f})."
        )
        if contingency.shape == (2, 2):
            try:
                _, fp = stats.fisher_exact(contingency.to_numpy())
                if np.isfinite(fp):
                    fisher_p = float(fp)
                    test_used = "fisher_exact"
                    warning_msg += f" Computed Fisher's exact p={fisher_p:.4f}."
            except Exception:
                pass

    return {
        "test_name": "Chi-square Test",
        "test_used": test_used,
        "variables": f"{cat1} × {cat2}",
        "groups": f"{contingency.shape[0]}×{contingency.shape[1]} table",
        "statistic": round(float(stat), 4),
        "p_value": float(p),
        "fisher_exact_p_value": fisher_p,
        "dof": int(dof),
        "effect_size": round(cramers_v, 4),
        "effect_size_metric": "cramers_v",
        "effect_size_label": _cramers_v_label(cramers_v),
        "significance_level": float(alpha),
        "significant": bool((fisher_p if fisher_p is not None else p) < alpha),
        "expected_min": round(min_expected, 4),
        "low_expected_cells": low_cells,
        "total_cells": total_cells,
        "reliable": (not assumption_questionable) or (fisher_p is not None),
        "warning": warning_msg,
        "interpretation": (
            "Statistically significant association detected (note: sparse expected frequencies)."
            if (p < alpha and assumption_questionable)
            else "Statistically significant association detected."
            if p < alpha
            else "Insufficient evidence of association."
        ),
    }


def calculate_descriptive_stats(df: pd.DataFrame, numeric_cols: List[str]) -> List[Dict[str, Any]]:
    results = []
    for col in numeric_cols:
        if col not in df.columns:
            continue
        series = _clean_numeric_series(df[col])
        if len(series) == 0:
            continue

        q1 = float(series.quantile(0.25))
        q3 = float(series.quantile(0.75))

        stat = {
            "column": col,
            "count": int(series.count()),
            "mean": float(series.mean()),
            "median": float(series.median()),
            "mode": float(series.mode()[0]) if not series.mode().empty else None,
            "min": float(series.min()),
            "max": float(series.max()),
            "range": float(series.max() - series.min()),
            "variance": float(series.var()) if len(series) > 1 else 0.0,
            "std": float(series.std()) if len(series) > 1 else 0.0,
            "q1": q1,
            "q3": q3,
            "iqr": q3 - q1,
            "skewness": float(series.skew()) if len(series) > 2 else 0.0,
            "kurtosis": float(series.kurt()) if len(series) > 3 else 0.0,
        }
        results.append(stat)
    return results


def calculate_categorical_stats(df: pd.DataFrame, categorical_cols: List[str]) -> List[Dict[str, Any]]:
    results = []
    for col in categorical_cols:
        if col not in df.columns:
            continue
        series = df[col]
        missing = int(series.isna().sum())
        valid_series = series.dropna()

        if len(valid_series) == 0:
            continue

        val_counts = valid_series.value_counts()
        most_frequent = val_counts.index[0] if not val_counts.empty else None
        freq = int(val_counts.iloc[0]) if not val_counts.empty else 0

        stat = {
            "column": col,
            "unique_values": int(valid_series.nunique()),
            "most_frequent": str(most_frequent) if most_frequent is not None else None,
            "frequency": freq,
            "percentage": round((freq / len(valid_series)) * 100, 2) if len(valid_series) > 0 else 0.0,
            "missing_values": missing,
        }
        results.append(stat)
    return results


def _empty_correlation_response(
    method: str = "pearson",
    sample_size: int = 0,
    sampled: bool = False,
    min_periods: int = MIN_CORR_OVERLAP,
    insufficient_data: bool = True,
    warning: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "method": method,
        "x": [],
        "y": [],
        "z": [],
        "matrix": [],
        "strongest_positive": [],
        "strongest_negative": [],
        "sample_size": sample_size,
        "sampled": sampled,
        "min_periods_required": min_periods,
        "insufficient_data": insufficient_data,
        "warning": warning,
    }


def calculate_correlations(df: pd.DataFrame, numeric_cols: List[str]) -> Dict[str, Any]:
    valid_input_cols = [c for c in numeric_cols if c in df.columns]
    sampled = len(df) > MAX_STATS_SAMPLE_ROWS
    if len(valid_input_cols) < 2:
        return _empty_correlation_response(
            sample_size=min(len(df), MAX_STATS_SAMPLE_ROWS),
            sampled=sampled,
            insufficient_data=True,
            warning="Fewer than two numeric columns available for correlation analysis.",
        )

    work = df[valid_input_cols].sample(n=MAX_STATS_SAMPLE_ROWS, random_state=42) if sampled else df[valid_input_cols]
    df_num = work.apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna(axis=1, how="all")
    valid_cols = list(df_num.columns)
    n_rows = len(df_num)
    min_periods_req = max(MIN_CORR_OVERLAP, int(0.05 * n_rows))

    if len(valid_cols) < 2 or n_rows < MIN_CORR_OVERLAP:
        return _empty_correlation_response(
            sample_size=n_rows,
            sampled=sampled,
            min_periods=min_periods_req,
            insufficient_data=True,
            warning=f"Insufficient valid numeric observations (found {n_rows}, require at least {MIN_CORR_OVERLAP}).",
        )

    skewness = df_num.skew().abs().max()
    method = "spearman" if pd.notna(skewness) and skewness > 1 else "pearson"

    corr_matrix = df_num.corr(method=method, min_periods=min_periods_req)
    z_values = corr_matrix.replace({np.nan: None}).values.tolist()

    pairs = []
    for i in range(len(valid_cols)):
        for j in range(i + 1, len(valid_cols)):
            val = corr_matrix.iloc[i, j]
            if not pd.isna(val) and np.isfinite(val):
                pairs.append((valid_cols[i], valid_cols[j], float(val)))

    pairs.sort(key=lambda x: x[2], reverse=True)
    strongest_pos = [{"feature_a": p[0], "feature_b": p[1], "correlation": round(p[2], 3)} for p in pairs if p[2] > 0]
    strongest_neg = [{"feature_a": p[0], "feature_b": p[1], "correlation": round(p[2], 3)} for p in pairs if p[2] < 0]

    insufficient_pairs = len(pairs) == 0
    warning_msg = (
        f"No column pairs met the minimum pairwise valid observation threshold ({min_periods_req} rows)."
        if insufficient_pairs
        else None
    )

    return {
        "method": method,
        "x": valid_cols,
        "y": valid_cols,
        "z": z_values,
        "matrix": z_values,
        "strongest_positive": strongest_pos[:5],
        "strongest_negative": strongest_neg[::-1][:5],
        "sample_size": n_rows,
        "sampled": sampled,
        "min_periods_required": min_periods_req,
        "insufficient_data": insufficient_pairs,
        "warning": warning_msg,
    }


def run_hypothesis_tests(
    df: pd.DataFrame,
    numeric_cols: List[str],
    cat_cols: List[str],
    alpha: float = 0.05,
) -> List[Dict[str, Any]]:
    tests: List[Dict[str, Any]] = []
    if df is None or df.empty:
        return tests

    work_df = df.sample(n=MAX_STATS_SAMPLE_ROWS, random_state=42) if len(df) > MAX_STATS_SAMPLE_ROWS else df

    # 1. T-test / ANOVA (Numerical vs Categorical)
    for cat in cat_cols[:3]:
        if cat not in work_df.columns:
            continue
        series = work_df[cat].dropna()
        unique_vals = series.unique()
        if len(unique_vals) == 2:
            group1, group2 = unique_vals[0], unique_vals[1]
            for num in numeric_cols[:5]:
                if num not in work_df.columns:
                    continue
                g1_data = _clean_numeric_series(work_df.loc[work_df[cat] == group1, num])
                g2_data = _clean_numeric_series(work_df.loc[work_df[cat] == group2, num])
                if len(g1_data) >= MIN_GROUP_SIZE and len(g2_data) >= MIN_GROUP_SIZE:
                    if g1_data.std(ddof=1) == 0 and g2_data.std(ddof=1) == 0:
                        continue
                    stat, p = stats.ttest_ind(g1_data, g2_data, equal_var=False)
                    if np.isfinite(p) and np.isfinite(stat):
                        n1, n2 = len(g1_data), len(g2_data)
                        v1, v2 = float(g1_data.var(ddof=1)), float(g2_data.var(ddof=1))
                        pooled_sd = float(np.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / max(1, n1 + n2 - 2)))
                        cohens_d = float((g1_data.mean() - g2_data.mean()) / pooled_sd) if pooled_sd > 0 else 0.0
                        tests.append({
                            "test_name": "Independent t-test",
                            "variables": f"{num} by {cat}",
                            "groups": f"{group1} vs {group2}",
                            "statistic": round(float(stat), 4),
                            "p_value": float(p),
                            "effect_size": round(cohens_d, 4),
                            "effect_size_metric": "cohens_d",
                            "effect_size_label": _cohens_d_label(abs(cohens_d)),
                            "significance_level": float(alpha),
                            "significant": bool(p < alpha),
                            "reliable": True,
                            "warning": None,
                            "interpretation": "Statistically significant difference detected." if p < alpha else "Insufficient evidence of statistical significance.",
                        })
        elif 2 < len(unique_vals) <= 5:
            for num in numeric_cols[:5]:
                if num not in work_df.columns:
                    continue
                groups = [_clean_numeric_series(work_df.loc[work_df[cat] == g, num]) for g in unique_vals]
                groups = [g for g in groups if len(g) >= MIN_GROUP_SIZE]
                if len(groups) >= 2 and any(g.std(ddof=1) > 0 for g in groups):
                    stat, p = stats.f_oneway(*groups)
                    if np.isfinite(p) and np.isfinite(stat):
                        all_vals = np.concatenate([g.to_numpy(dtype=float) for g in groups])
                        grand_mean = float(np.mean(all_vals))
                        ss_between = float(sum(len(g) * (float(g.mean()) - grand_mean) ** 2 for g in groups))
                        ss_total = float(np.sum((all_vals - grand_mean) ** 2))
                        eta_sq = ss_between / ss_total if ss_total > 0 else 0.0
                        eta_label = "negligible" if eta_sq < 0.01 else ("small" if eta_sq < 0.06 else ("medium" if eta_sq < 0.14 else "large"))
                        tests.append({
                            "test_name": "One-way ANOVA",
                            "variables": f"{num} by {cat}",
                            "groups": f"{len(groups)} groups",
                            "statistic": round(float(stat), 4),
                            "p_value": float(p),
                            "effect_size": round(eta_sq, 4),
                            "effect_size_metric": "eta_squared",
                            "effect_size_label": eta_label,
                            "significance_level": float(alpha),
                            "significant": bool(p < alpha),
                            "reliable": True,
                            "warning": None,
                            "interpretation": "Statistically significant difference detected across groups." if p < alpha else "Insufficient evidence of statistical significance.",
                        })

    # 2. Chi-square (Categorical vs Categorical)
    for i in range(min(3, len(cat_cols))):
        for j in range(i + 1, min(4, len(cat_cols))):
            cat1, cat2 = cat_cols[i], cat_cols[j]
            if cat1 not in work_df.columns or cat2 not in work_df.columns:
                continue
            if work_df[cat1].nunique(dropna=True) <= 10 and work_df[cat2].nunique(dropna=True) <= 10:
                chi_res = run_chi_square_test(work_df[cat1], work_df[cat2], cat1, cat2, alpha=alpha)
                if chi_res is not None:
                    tests.append(chi_res)

    # Apply Benjamini-Hochberg FDR correction across all collected tests
    apply_benjamini_hochberg(tests, alpha=alpha)

    tests.sort(key=lambda x: (x.get("adjusted_p_value") is None, x.get("adjusted_p_value") if x.get("adjusted_p_value") is not None else 1.0))
    return tests[:15]
