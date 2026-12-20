import numpy as np
import pandas as pd
from typing import Dict, List, Optional
from sklearn.base import BaseEstimator, TransformerMixin


class DataLensFeatureEngineer(BaseEstimator, TransformerMixin):
    """
    Leak-free, serializable feature engineering transformer.
    Learns date columns, frequency maps, outlier clipping bounds, and derived
    numeric feature schemas strictly from training data during fit(), and applies
    identical transformations in transform() for single-row, batch, and exported models.
    """

    def __init__(
        self,
        enable_engineering: bool = True,
        high_card_threshold: int = 8,
        clip_outliers: bool = True,
        add_nonlinear: bool = True,
    ):
        self.enable_engineering = enable_engineering
        self.high_card_threshold = high_card_threshold
        self.clip_outliers = clip_outliers
        self.add_nonlinear = add_nonlinear

    def fit(self, X, y=None):
        X_df = pd.DataFrame(X).copy()
        self.input_features_ = list(X_df.columns)
        self.date_cols_: List[str] = []
        self.freq_maps_: Dict[str, Dict[str, float]] = {}
        self.len_cols_: List[str] = []
        self.clip_bounds_: Dict[str, tuple] = {}
        self.num_cols_: List[str] = []
        self.sq_cols_: List[str] = []
        self.interaction_pair_: Optional[tuple] = None

        out_cols = list(self.input_features_)

        if self.enable_engineering:
            obj_cols = [
                c for c in self.input_features_
                if pd.api.types.is_string_dtype(X_df[c])
                or X_df[c].dtype == "object"
                or isinstance(X_df[c].dtype, pd.CategoricalDtype)
            ]
            for oc in obj_cols:
                sample_vals = X_df[oc].dropna().astype(str).head(20)
                if not sample_vals.empty:
                    parsed = pd.to_datetime(sample_vals, errors="coerce", format="mixed")
                    if parsed.notna().mean() >= 0.7:
                        self.date_cols_.append(oc)
                        for col_out in (f"{oc}_year", f"{oc}_month", f"{oc}_dow"):
                            if col_out not in out_cols:
                                out_cols.append(col_out)
                        continue
                    if X_df[oc].nunique(dropna=True) > self.high_card_threshold:
                        # Compute normalized frequencies strictly on training data
                        freq_map = X_df[oc].dropna().astype(str).value_counts(normalize=True).to_dict()
                        self.freq_maps_[oc] = {str(k): float(v) for k, v in freq_map.items()}
                        self.len_cols_.append(oc)
                        for col_out in (f"{oc}_freq", f"{oc}_len"):
                            if col_out not in out_cols:
                                out_cols.append(col_out)

            self.num_cols_ = [
                c for c in self.input_features_
                if pd.api.types.is_numeric_dtype(X_df[c]) and not pd.api.types.is_bool_dtype(X_df[c])
            ]
            if self.clip_outliers:
                for nc in self.num_cols_:
                    s_num = pd.to_numeric(X_df[nc], errors="coerce")
                    q_low, q_hi = s_num.quantile(0.01), s_num.quantile(0.99)
                    if pd.notna(q_low) and pd.notna(q_hi) and q_hi > q_low:
                        self.clip_bounds_[nc] = (float(q_low), float(q_hi))

            if self.add_nonlinear:
                self.sq_cols_ = [sc for sc in self.num_cols_[:3] if f"{sc}_sq" not in out_cols]
                for sc in self.sq_cols_:
                    out_cols.append(f"{sc}_sq")
                if len(self.num_cols_) >= 2:
                    c1, c2 = self.num_cols_[0], self.num_cols_[1]
                    if f"{c1}_x_{c2}" not in out_cols and f"{c1}_div_{c2}" not in out_cols:
                        self.interaction_pair_ = (c1, c2)
                        out_cols.extend([f"{c1}_x_{c2}", f"{c1}_div_{c2}"])

        self.feature_names_out_ = out_cols
        return self

    def transform(self, X):
        X_df = pd.DataFrame(X).copy()
        for col in self.input_features_:
            if col not in X_df.columns:
                X_df[col] = np.nan
        X_df = X_df[self.input_features_].copy()

        if self.enable_engineering:
            for dc in self.date_cols_:
                full_dt = pd.to_datetime(X_df[dc], errors="coerce", format="mixed")
                X_df[f"{dc}_year"] = full_dt.dt.year.fillna(0)
                X_df[f"{dc}_month"] = full_dt.dt.month.fillna(0)
                X_df[f"{dc}_dow"] = full_dt.dt.dayofweek.fillna(0)

            for fc, fmap in self.freq_maps_.items():
                # Safe, documented fallback 0.0 for unseen or missing categories
                mapped = X_df[fc].where(X_df[fc].notna(), None).map(
                    lambda v: fmap.get(str(v), 0.0) if v is not None else 0.0
                )
                X_df[f"{fc}_freq"] = pd.to_numeric(mapped, errors="coerce").fillna(0.0)

            for lc in self.len_cols_:
                X_df[f"{lc}_len"] = X_df[lc].fillna("").astype(str).str.len()

            for nc, (q_low, q_hi) in self.clip_bounds_.items():
                X_df[nc] = pd.to_numeric(X_df[nc], errors="coerce").clip(lower=q_low, upper=q_hi)

            for sc in self.sq_cols_:
                X_df[f"{sc}_sq"] = pd.to_numeric(X_df[sc], errors="coerce").fillna(0.0) ** 2

            if self.interaction_pair_:
                c1, c2 = self.interaction_pair_
                s1 = pd.to_numeric(X_df[c1], errors="coerce").fillna(0.0)
                s2 = pd.to_numeric(X_df[c2], errors="coerce").fillna(0.0)
                X_df[f"{c1}_x_{c2}"] = s1 * s2
                denom = pd.to_numeric(X_df[c2], errors="coerce").replace(0, np.nan)
                X_df[f"{c1}_div_{c2}"] = (s1 / denom).fillna(0.0)

        return X_df[self.feature_names_out_]

    def get_feature_names_out(self, input_features=None):
        return np.array(self.feature_names_out_, dtype=object)
