import re
from typing import Any, Dict, List
import warnings
import numpy as np
import pandas as pd

_CURRENCY_RE = re.compile(r"^\s*[$€£₹]\s*-?[\d,]+(?:\.\d+)?\s*$")
_PERCENT_RE = re.compile(r"^\s*-?[\d,]+(?:\.\d+)?\s*%\s*$")
_NON_NEGATIVE_COL_RE = re.compile(
    r"(^|_)(age|price|cost|amount|qty|quantity|salary|revenue|count|duration|tenure|weight|height)(_|$)",
    re.IGNORECASE,
)


def _infer_semantic_type(series: pd.Series, col_name: str) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"

    non_null = series.dropna()
    n = len(non_null)
    if n == 0:
        return "empty"

    col_lower = str(col_name).lower()
    unique_count = int(non_null.nunique())
    unique_ratio = unique_count / max(n, 1)

    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"

    if pd.api.types.is_numeric_dtype(series):
        if unique_ratio > 0.95 and n >= 10 and any(k in col_lower for k in ("id", "key", "code", "uuid")):
            return "id_key"
        if unique_count <= 2:
            vals = set(non_null.unique().tolist())
            if vals.issubset({0, 1, 0.0, 1.0}):
                return "boolean"
        return "numeric_continuous" if unique_count > 15 else "numeric_discrete"

    # String / object inspection on bounded sample for laptop safety
    sample = non_null.head(200).astype(str).str.strip()
    if len(sample) == 0:
        return "empty"

    lower_vals = set(sample.str.lower().unique().tolist())
    if lower_vals.issubset({"true", "false", "yes", "no", "y", "n", "0", "1"}) and len(lower_vals) <= 4:
        return "boolean_text"

    currency_hits = sum(bool(_CURRENCY_RE.match(v)) for v in sample)
    if currency_hits / len(sample) >= 0.7:
        return "currency"

    percent_hits = sum(bool(_PERCENT_RE.match(v)) for v in sample)
    if percent_hits / len(sample) >= 0.7:
        return "percentage"

    numeric_cleaned = sample.str.replace(",", "", regex=False)
    num_parsed = pd.to_numeric(numeric_cleaned, errors="coerce")
    if num_parsed.notna().mean() >= 0.8:
        return "numeric_text"

    if not sample.str.isnumeric().all():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                dt_parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
            except TypeError:
                dt_parsed = pd.to_datetime(sample, errors="coerce")
        if dt_parsed.notna().mean() >= 0.75:
            return "datetime_text"

    if unique_ratio > 0.95 and n >= 10 and any(k in col_lower for k in ("id", "key", "code", "email", "uuid")):
        return "id_key"

    if unique_count <= 20:
        return "categorical_low"
    if unique_ratio < 0.7:
        return "categorical_high"
    return "free_text"


def analyze_quality(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Analyzes data quality and computes a 0-100 overall score plus 5 sub-dimensions
    (completeness, uniqueness, validity, consistency, ml_readiness) and semantic type hints.
    """
    total_rows = len(df)
    total_cols = len(df.columns)

    if total_rows == 0:
        return {
            "score": 0,
            "issues": {},
            "stats": {"rows": 0, "cols": total_cols},
            "dimensions": {
                "completeness": 0,
                "uniqueness": 0,
                "validity": 0,
                "consistency": 0,
                "ml_readiness": 0,
            },
            "intelligence": {
                "semantic_types": {},
                "consistency_issues": {},
                "validity_issues": {},
                "near_duplicate_rows": 0,
                "high_skew_columns": [],
                "suggested_fixes": [],
            },
        }

    # Missing values
    missing = df.isna().sum().to_dict()
    total_missing = int(sum(missing.values()))

    # Exact & near duplicates
    duplicate_rows = int(df.duplicated().sum())
    near_duplicate_rows = 0
    str_cols = df.select_dtypes(include=["object", "string"]).columns.tolist()
    if str_cols and total_rows <= 50000:
        norm_df = df.copy()
        for sc in str_cols:
            norm_df[sc] = norm_df[sc].astype("string").str.strip().str.lower()
        norm_dups = int(norm_df.duplicated().sum())
        near_duplicate_rows = max(0, norm_dups - duplicate_rows)

    # Outliers, constant columns, semantic types, consistency & validity
    outliers_data: Dict[str, Any] = {}
    constant_columns: List[str] = []
    semantic_types: Dict[str, str] = {}
    consistency_issues: Dict[str, Dict[str, Any]] = {}
    validity_issues: Dict[str, Dict[str, Any]] = {}
    high_skew_columns: List[str] = []
    suggested_fixes: List[Dict[str, str]] = []

    for col in df.columns:
        col_str = str(col)
        sem_type = _infer_semantic_type(df[col], col_str)
        semantic_types[col_str] = sem_type

        if df[col].nunique(dropna=True) <= 1:
            constant_columns.append(col_str)

        # Consistency check on text columns (casing / whitespace variants)
        if col in str_cols:
            non_null_str = df[col].dropna().astype(str).head(5000)
            if len(non_null_str) > 0:
                raw_unique = int(non_null_str.nunique())
                norm_unique = int(non_null_str.str.strip().str.lower().nunique())
                ws_diff = int((non_null_str != non_null_str.str.strip()).sum())
                if norm_unique < raw_unique or ws_diff > 0:
                    consistency_issues[col_str] = {
                        "raw_variants": raw_unique,
                        "normalized_variants": norm_unique,
                        "whitespace_dirty_cells": ws_diff,
                        "recommended_fix": "trim_case",
                    }
                    suggested_fixes.append({
                        "column": col_str,
                        "issue": f"{raw_unique - norm_unique} casing variants / {ws_diff} trailing-space cells",
                        "action": "normalize_text: trim_case",
                    })

        # Validity checks for disguised numeric / currency / percentage / dates / impossible negatives
        if sem_type in ("currency", "percentage", "numeric_text"):
            validity_issues[col_str] = {
                "type": sem_type,
                "reason": f"Column '{col_str}' stores {sem_type.replace('_', ' ')} values as text instead of numeric.",
                "recommended_coercion": "currency" if sem_type == "currency" else ("percentage" if sem_type == "percentage" else "numeric"),
            }
            suggested_fixes.append({
                "column": col_str,
                "issue": validity_issues[col_str]["reason"],
                "action": f"coerce_types: {validity_issues[col_str]['recommended_coercion']}",
            })

        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
            series = pd.to_numeric(df[col], errors="coerce").dropna()
            if len(series) > 0:
                if _NON_NEGATIVE_COL_RE.search(col_str):
                    neg_count = int((series < 0).sum())
                    if neg_count > 0:
                        validity_issues[col_str] = {
                            "type": "negative_domain_violation",
                            "count": neg_count,
                            "reason": f"{neg_count} negative value(s) in domain-positive column '{col_str}'.",
                        }
                if len(series) > 20 and series.std() > 0:
                    skew = float(series.skew())
                    if abs(skew) > 2.0:
                        high_skew_columns.append(col_str)

            if len(series) > 10:
                q1 = float(series.quantile(0.25))
                q3 = float(series.quantile(0.75))
                iqr = float(q3 - q1)

                if iqr > 0:
                    lower = q1 - 1.5 * iqr
                    upper = q3 + 1.5 * iqr
                    outliers_count = int(((series < lower) | (series > upper)).sum())
                    if outliers_count > 0:
                        outliers_data[col_str] = {
                            "method": "IQR",
                            "count": outliers_count,
                            "percentage": round((outliers_count / total_rows) * 100, 2),
                            "lower_bound": round(float(lower), 4),
                            "upper_bound": round(float(upper), 4),
                        }
                else:
                    mean = float(series.mean())
                    std = float(series.std())
                    if std > 0:
                        z_scores = (series - mean) / std
                        outliers_count = int((z_scores.abs() > 3).sum())
                        if outliers_count > 0:
                            outliers_data[col_str] = {
                                "method": "Z-score",
                                "count": outliers_count,
                                "percentage": round((outliers_count / total_rows) * 100, 2),
                                "mean": round(float(mean), 4),
                                "std": round(float(std), 4),
                                "lower_bound": round(float(mean - 3 * std), 4),
                                "upper_bound": round(float(mean + 3 * std), 4),
                            }

    # Existing core Quality Score formula preserved for full compatibility
    missing_ratio = total_missing / (total_rows * total_cols) if (total_rows * total_cols) > 0 else 0
    missing_penalty = min(30, missing_ratio * 100 * 2)

    dup_ratio = duplicate_rows / total_rows if total_rows > 0 else 0
    dup_penalty = min(20, dup_ratio * 100 * 2)

    total_outliers = sum(v["count"] for v in outliers_data.values())
    outlier_ratio = total_outliers / (total_rows * max(1, len(outliers_data))) if outliers_data else 0
    outlier_penalty = min(10, outlier_ratio * 100 * 2)

    constant_penalty = min(10, len(constant_columns) * 5)

    score = 100.0 - missing_penalty - dup_penalty - outlier_penalty - constant_penalty
    score = max(0.0, round(score, 2))

    # 5-Dimension Breakdown
    near_dup_ratio = near_duplicate_rows / total_rows if total_rows > 0 else 0
    dimensions = {
        "completeness": round(max(0.0, 100.0 - min(100.0, missing_ratio * 100 * 2)), 1),
        "uniqueness": round(max(0.0, 100.0 - min(100.0, (dup_ratio + near_dup_ratio * 0.5) * 100 * 2)), 1),
        "validity": round(max(0.0, 100.0 - min(60.0, len(validity_issues) * 10.0) - min(40.0, outlier_ratio * 100)), 1),
        "consistency": round(max(0.0, 100.0 - min(100.0, len(consistency_issues) * 12.0)), 1),
        "ml_readiness": round(max(0.0, 100.0 - min(50.0, len(constant_columns) * 15.0) - min(50.0, len(high_skew_columns) * 6.0)), 1),
    }

    issues = {
        "missing": {k: int(v) for k, v in missing.items() if v > 0},
        "total_missing": total_missing,
        "duplicates": duplicate_rows,
        "outliers": outliers_data,
        "constant_columns": constant_columns,
    }

    return {
        "score": score,
        "issues": issues,
        "stats": {
            "rows": total_rows,
            "cols": total_cols,
        },
        "dimensions": dimensions,
        "intelligence": {
            "semantic_types": semantic_types,
            "consistency_issues": consistency_issues,
            "validity_issues": validity_issues,
            "near_duplicate_rows": near_duplicate_rows,
            "high_skew_columns": high_skew_columns,
            "suggested_fixes": suggested_fixes[:12],
        },
    }


def apply_cleaning(df: pd.DataFrame, decisions: Dict[str, Any]) -> pd.DataFrame:
    """
    Applies user-approved cleaning operations safely:
    - normalize_text: { col: "trim" | "trim_case" | "keep" }
    - coerce_types: { col: "numeric" | "currency" | "percentage" | "datetime" | "keep" }
    - duplicates: "remove" | "keep"
    - missing: { col: "median" | "mean" | "mode" | "drop" }
    - outliers: { col: "cap" | "remove" | "keep" }
    """
    clean_df = df.copy()

    # Optional pre-cleaning: Text normalization (trim whitespace / standardize casing)
    norm_dec = decisions.get("normalize_text") or {}
    for col, mode in norm_dec.items():
        if col in clean_df.columns:
            m = str(mode).lower()
            mask = clean_df[col].notna()
            if m == "trim":
                clean_df.loc[mask, col] = clean_df.loc[mask, col].astype(str).str.strip()
            elif m == "trim_case":
                clean_df.loc[mask, col] = clean_df.loc[mask, col].astype(str).str.strip().str.title()

    # Optional type coercion (currency / percentage / disguised numbers / dates)
    coerce_dec = decisions.get("coerce_types") or {}
    for col, target_type in coerce_dec.items():
        if col in clean_df.columns:
            t = str(target_type).lower()
            if t == "currency":
                cleaned_s = clean_df[col].astype(str).str.replace(r"[$€£₹,\s]", "", regex=True)
                clean_df[col] = pd.to_numeric(cleaned_s, errors="coerce")
            elif t == "percentage":
                cleaned_s = clean_df[col].astype(str).str.replace(r"[%\s,]", "", regex=True)
                clean_df[col] = pd.to_numeric(cleaned_s, errors="coerce")
            elif t == "numeric":
                cleaned_s = clean_df[col].astype(str).str.replace(",", "", regex=False).str.strip()
                clean_df[col] = pd.to_numeric(cleaned_s, errors="coerce")
            elif t == "datetime":
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    try:
                        parsed = pd.to_datetime(clean_df[col], errors="coerce", format="mixed")
                    except TypeError:
                        parsed = pd.to_datetime(clean_df[col], errors="coerce")
                clean_df[col] = parsed.dt.strftime("%Y-%m-%d").where(parsed.notna(), None)

    # 1. Deduplication
    if decisions.get("duplicates") == "remove":
        clean_df = clean_df.drop_duplicates()

    # 2. Missing Value Imputation / Drop
    missing_dec = decisions.get("missing", {})
    for col, method in missing_dec.items():
        if col in clean_df.columns:
            m = str(method).lower()
            if m == "mean":
                if pd.api.types.is_numeric_dtype(clean_df[col]) and not pd.api.types.is_bool_dtype(clean_df[col]):
                    mean_val = clean_df[col].mean()
                    if pd.notna(mean_val):
                        clean_df[col] = clean_df[col].fillna(mean_val)
                elif not clean_df[col].mode().empty:
                    clean_df[col] = clean_df[col].fillna(clean_df[col].mode()[0])
            elif m == "median":
                if pd.api.types.is_numeric_dtype(clean_df[col]) and not pd.api.types.is_bool_dtype(clean_df[col]):
                    med_val = clean_df[col].median()
                    if pd.notna(med_val):
                        clean_df[col] = clean_df[col].fillna(med_val)
                elif not clean_df[col].mode().empty:
                    clean_df[col] = clean_df[col].fillna(clean_df[col].mode()[0])
            elif m == "mode":
                if not clean_df[col].mode().empty:
                    clean_df[col] = clean_df[col].fillna(clean_df[col].mode()[0])
            elif m == "drop":
                clean_df = clean_df.dropna(subset=[col])

    # 3. Outlier Handling (Cap / Remove)
    outlier_dec = decisions.get("outliers", {})
    for col, method in outlier_dec.items():
        m = str(method).lower()
        if col in clean_df.columns and pd.api.types.is_numeric_dtype(clean_df[col]) and not pd.api.types.is_bool_dtype(clean_df[col]):
            series = pd.to_numeric(clean_df[col], errors="coerce").dropna()
            if len(series) > 0:
                q1 = series.quantile(0.25)
                q3 = series.quantile(0.75)
                iqr = q3 - q1
                if iqr > 0:
                    lower = q1 - 1.5 * iqr
                    upper = q3 + 1.5 * iqr
                else:
                    mean = series.mean()
                    std = series.std()
                    if std > 0:
                        lower = mean - 3 * std
                        upper = mean + 3 * std
                    else:
                        lower = series.min()
                        upper = series.max()

                if m == "remove":
                    clean_df = clean_df[((clean_df[col] >= lower) & (clean_df[col] <= upper)) | clean_df[col].isna()]
                elif m == "cap":
                    clean_df[col] = np.clip(clean_df[col], lower, upper)

    return clean_df.reset_index(drop=True)


def preview_cleaning(df: pd.DataFrame, decisions: Dict[str, Any]) -> Dict[str, Any]:
    """
    Simulates apply_cleaning safely in memory without modifying disk state and returns
    score deltas, row deltas, and concrete sample cell/row diffs for human review.
    """
    before_report = analyze_quality(df)
    preview_df = apply_cleaning(df, decisions)
    after_report = analyze_quality(preview_df)

    sample_changes: List[Dict[str, Any]] = []
    # Compare value transformations across surviving index positions up to 1500 rows for speed
    max_scan = min(len(df), len(preview_df), 1500)
    if len(df) == len(preview_df):
        for col in df.columns:
            if col not in preview_df.columns:
                continue
            for idx in range(max_scan):
                old_val = df[col].iloc[idx]
                new_val = preview_df[col].iloc[idx]
                if pd.isna(old_val) and pd.isna(new_val):
                    continue
                if old_val != new_val:
                    sample_changes.append({
                        "row_index": idx,
                        "column": str(col),
                        "before": None if pd.isna(old_val) else str(old_val),
                        "after": None if pd.isna(new_val) else str(round(float(new_val), 4) if isinstance(new_val, (float, np.floating)) else new_val),
                    })
                    if len(sample_changes) >= 8:
                        break
            if len(sample_changes) >= 8:
                break

    return {
        "rows_before": int(len(df)),
        "rows_after": int(len(preview_df)),
        "rows_removed": int(max(0, len(df) - len(preview_df))),
        "score_before": before_report["score"],
        "score_after": after_report["score"],
        "score_delta": round(after_report["score"] - before_report["score"], 2),
        "dimensions_before": before_report.get("dimensions", {}),
        "dimensions_after": after_report.get("dimensions", {}),
        "sample_changes": sample_changes,
    }
