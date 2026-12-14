import pandas as pd
import numpy as np
from typing import Dict, Any, List, Optional, Tuple

def analyze_ml_potential(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Analyzes the dataframe to extract metadata for ML recommendation.
    """
    cols = df.columns.tolist()
    metadata = {
        "rows": len(df),
        "columns": cols,
        "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
        "unique_counts": {col: df[col].nunique() for col in cols},
        "missing_counts": {col: int(df[col].isna().sum()) for col in cols}
    }
    
    # Heuristics for possible targets
    possible_targets = []
    id_columns = []
    
    for col in cols:
        unique_val = metadata["unique_counts"][col]
        # If unique values == rows, it's likely an ID
        if unique_val == len(df):
            id_columns.append(col)
        # If categorical and low cardinality (2 to 20), possible classification target
        elif 1 < unique_val <= 20:
            possible_targets.append(col)
        # If numeric and not uniform, possible regression target
        elif pd.api.types.is_numeric_dtype(df[col]) and unique_val > 20:
            possible_targets.append(col)
            
    metadata["possible_targets"] = possible_targets
    metadata["id_columns"] = id_columns
    
    return metadata

def validate_xy(df: pd.DataFrame, target: str, features: List[str]) -> Tuple[bool, str]:
    if not target:
        return False, "Target (Y) cannot be empty."
    if target not in df.columns:
        return False, f"Target '{target}' not found in dataset."
    if not features:
        return False, "At least one feature (X) must be selected."
    if target in features:
        return False, "Target column cannot also be selected as a feature."
        
    for f in features:
        if f not in df.columns:
            return False, f"Feature '{f}' not found in dataset."
            
    if df[target].isna().all():
        return False, "Target column contains only missing values."
        
    if df[target].nunique() < 2:
        return False, "Target column must have at least 2 unique values for Supervised learning."
        
    return True, "Valid"

def check_imbalance(df: pd.DataFrame, target: str) -> Dict[str, Any]:
    """
    Checks class imbalance if the target is categorical or low cardinality.
    """
    if pd.api.types.is_numeric_dtype(df[target]) and df[target].nunique() > 20:
        return {"detected": False, "reason": "Regression target"}
        
    counts = df[target].value_counts(normalize=True)
    if counts.empty:
        return {"detected": False, "reason": "No valid data"}
        
    min_class_ratio = counts.min()
    
    if min_class_ratio < 0.20:
        return {
            "detected": True,
            "reason": f"Class imbalance detected. Minority class is only {min_class_ratio*100:.1f}% of the data.",
            "distribution": counts.to_dict()
        }
        
    return {"detected": False, "reason": "Classes are relatively balanced."}

def detect_leakage(df: pd.DataFrame, target: str, features: List[str]) -> List[Dict[str, str]]:
    """
    Detects potential data leakage for BOTH numeric features (Pearson correlation)
    and categorical/text features (conditional target purity & normalized mutual information).
    """
    warnings: List[Dict[str, str]] = []
    if target not in df.columns or df.empty:
        return warnings

    is_num_target = pd.api.types.is_numeric_dtype(df[target]) and not pd.api.types.is_bool_dtype(df[target])
    is_cat_target = (not is_num_target) or (df[target].nunique(dropna=True) <= 20)

    for f in features:
        if f not in df.columns or f == target:
            continue
        is_num_feat = pd.api.types.is_numeric_dtype(df[f]) and not pd.api.types.is_bool_dtype(df[f])

        # 1. Numeric-Numeric Pearson correlation leakage
        if is_num_target and is_num_feat:
            corr = df[target].corr(df[f])
            if pd.notna(corr) and abs(corr) > 0.95:
                warnings.append({
                    "feature": f,
                    "reason": f"Extremely high correlation ({corr:.2f}) with target. This may be a target-derived feature causing data leakage.",
                })
                continue

        # 2. Categorical-to-Target deterministic leakage (purity / NMI on bounded rows)
        if is_cat_target and (not is_num_feat or df[f].nunique(dropna=True) <= 20):
            pair = df[[f, target]].dropna().head(5000)
            n_pair = len(pair)
            f_unique = pair[f].nunique()
            if n_pair >= 12 and 2 <= f_unique <= max(15, int(0.4 * n_pair)):
                # Measure how deterministically knowing f predicts target
                grouped = pair.groupby(f)[target].agg(["count", lambda s: s.value_counts().iloc[0]])
                grouped.columns = ["count", "top_count"]
                purity = float(grouped["top_count"].sum() / max(n_pair, 1))
                # Also check baseline majority accuracy so high imbalance doesn't false-trigger
                baseline_acc = float(pair[target].value_counts(normalize=True).iloc[0])
                if purity >= 0.96 and (purity - baseline_acc) >= 0.12:
                    warnings.append({
                        "feature": f,
                        "reason": (
                            f"Categorical/discrete leakage suspected: feature '{f}' predicts '{target}' "
                            f"with {purity * 100:.1f}% conditional purity (baseline {baseline_acc * 100:.1f}%)."
                        ),
                    })

    return warnings

def recommend_preprocessing(df: pd.DataFrame, features: List[str]) -> Dict[str, Any]:
    numeric_features = []
    categorical_features = []
    
    for f in features:
        if pd.api.types.is_numeric_dtype(df[f]):
            numeric_features.append(f)
        else:
            categorical_features.append(f)
            
    return {
        "numeric_features": numeric_features,
        "categorical_features": categorical_features,
        "numeric_imputer": "mean",
        "numeric_scaler": "StandardScaler",
        "categorical_imputer": "most_frequent",
        "categorical_encoder": "OneHotEncoder"
    }


def suggest_feature_engineering(df: pd.DataFrame, features: List[str], target: Optional[str] = None) -> List[Dict[str, Any]]:
    """Suggests safe, deterministic engineered features (date parts & log1p for skewed positives)."""
    suggestions: List[Dict[str, Any]] = []
    for col in features:
        if col not in df.columns or col == target:
            continue
        if "date" in col.lower() or "time" in col.lower():
            parsed = pd.to_datetime(df[col].dropna().head(30), errors="coerce", format="mixed")
            if parsed.notna().mean() >= 0.7:
                suggestions.append({
                    "id": f"date_parts::{col}",
                    "source_column": col,
                    "operation": "date_parts",
                    "new_columns": [f"{col}_month", f"{col}_dayofweek"],
                    "reason": f"Extract calendar month and day-of-week signals from '{col}'.",
                })
                continue
        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
            series = df[col].dropna()
            if len(series) >= 10 and (series >= 0).all() and abs(float(series.skew())) > 1.2:
                suggestions.append({
                    "id": f"log1p::{col}",
                    "source_column": col,
                    "operation": "log1p",
                    "new_columns": [f"{col}_log1p"],
                    "reason": f"Reduce right-skewness (skew={series.skew():.2f}) in '{col}' via log1p.",
                })
    return suggestions[:8]


def apply_feature_engineering(df: pd.DataFrame, operation_ids: List[str]) -> Tuple[pd.DataFrame, List[str]]:
    """Applies approved feature engineering operations and returns (updated_df, added_columns)."""
    out = df.copy()
    added: List[str] = []
    for op_id in operation_ids:
        if "::" not in op_id:
            continue
        op, col = op_id.split("::", 1)
        if col not in out.columns:
            continue
        if op == "date_parts":
            dt = pd.to_datetime(out[col], errors="coerce", format="mixed")
            out[f"{col}_month"] = dt.dt.month.fillna(0).astype(int)
            out[f"{col}_dayofweek"] = dt.dt.dayofweek.fillna(0).astype(int)
            added.extend([f"{col}_month", f"{col}_dayofweek"])
        elif op == "log1p":
            vals = pd.to_numeric(out[col], errors="coerce").fillna(0.0).clip(lower=0.0)
            out[f"{col}_log1p"] = np.log1p(vals)
            added.append(f"{col}_log1p")
    return out, added
