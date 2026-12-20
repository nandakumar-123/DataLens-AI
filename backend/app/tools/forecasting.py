from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


def compute_interactive_explore(
    df: pd.DataFrame,
    filter_col: Optional[str] = None,
    filter_val: Optional[str] = None,
) -> Dict[str, Any]:
    """Computes filterable cohort options, headline KPIs, and summary chart data."""
    if df.empty:
        return {"rows": 0, "columns": 0, "filters": [], "kpis": [], "chart": None}

    num_cols = [
        c for c in df.select_dtypes(include=[np.number]).columns.tolist()
        if not pd.api.types.is_bool_dtype(df[c])
    ]
    cat_cols = [c for c in df.columns if c not in num_cols]

    # Detect date columns
    date_cols: List[str] = []
    for col in df.columns:
        if "date" in col.lower() or "time" in col.lower():
            parsed = pd.to_datetime(df[col].dropna().head(40), errors="coerce", format="mixed")
            if parsed.notna().mean() >= 0.7:
                date_cols.append(col)

    filters = []
    for col in cat_cols:
        if col in date_cols:
            continue
        nunique = int(df[col].nunique(dropna=True))
        if 2 <= nunique <= 25:
            vals = [str(v) for v in df[col].dropna().astype(str).value_counts().head(20).index.tolist()]
            filters.append({"column": col, "values": vals})

    filtered = df
    if filter_col and filter_val and filter_col in df.columns:
        filtered = df[df[filter_col].astype(str) == str(filter_val)]

    kpis = [
        {"name": "Filtered Rows", "value": f"{len(filtered):,}"},
        {"name": "Share of Dataset", "value": f"{(len(filtered) / max(len(df), 1)) * 100:.1f}%"},
    ]
    for col in num_cols[:2]:
        if not filtered.empty:
            kpis.append({"name": f"Mean {col}", "value": f"{filtered[col].mean():,.2f}"})
            kpis.append({"name": f"Total {col}", "value": f"{filtered[col].sum():,.2f}"})

    chart = None
    primary_metric = num_cols[0] if num_cols else None
    chart_cat = next((c for c in cat_cols if c not in date_cols and c != filter_col and 2 <= df[c].nunique(dropna=True) <= 20), None)
    if chart_cat and primary_metric and not filtered.empty:
        agg = (
            filtered.groupby(chart_cat, as_index=False)[primary_metric]
            .sum()
            .sort_values(by=primary_metric, ascending=False)
            .head(10)
        )
        chart = {
            "type": "bar",
            "title": f"Top {chart_cat} by {primary_metric}",
            "x_axis": chart_cat,
            "y_axis": primary_metric,
            "data": agg.to_dict(orient="records"),
        }

    return {
        "rows": int(len(filtered)),
        "total_rows": int(len(df)),
        "columns": int(len(df.columns)),
        "date_columns": date_cols,
        "numeric_columns": num_cols,
        "filters": filters[:6],
        "active_filter": {"column": filter_col, "value": filter_val} if filter_col and filter_val else None,
        "kpis": kpis[:6],
        "chart": chart,
    }


def compute_timeseries_forecast(
    df: pd.DataFrame,
    date_col: Optional[str] = None,
    metric_col: Optional[str] = None,
    horizon: int = 12,
) -> Dict[str, Any]:
    """
    Aggregates a date column + numeric metric chronologically and produces a
    trend + residual-band forecast for the next `horizon` periods.
    """
    num_cols = [
        c for c in df.select_dtypes(include=[np.number]).columns.tolist()
        if not pd.api.types.is_bool_dtype(df[c])
    ]
    if not num_cols:
        raise ValueError("No numerical metric column available for forecasting.")

    chosen_metric = metric_col if metric_col in num_cols else num_cols[0]

    chosen_date = date_col
    if not chosen_date or chosen_date not in df.columns:
        for col in df.columns:
            if "date" in col.lower() or "time" in col.lower():
                parsed = pd.to_datetime(df[col].dropna().head(40), errors="coerce", format="mixed")
                if parsed.notna().mean() >= 0.7:
                    chosen_date = col
                    break

    if not chosen_date:
        raise ValueError("No valid date/time column detected in this dataset for forecasting.")

    dt = pd.to_datetime(df[chosen_date], errors="coerce", format="mixed")
    tmp = pd.DataFrame({"dt": dt, "val": pd.to_numeric(df[chosen_metric], errors="coerce")}).dropna()
    if len(tmp) < 3:
        raise ValueError("Not enough valid time-series observations to generate a forecast.")

    # Aggregate by month if spanning > 45 days, else by day
    span_days = (tmp["dt"].max() - tmp["dt"].min()).days
    freq = "M" if span_days > 45 else "D"
    tmp["period"] = tmp["dt"].dt.to_period(freq)
    grouped = tmp.groupby("period", as_index=False)["val"].sum().sort_values("period")

    if len(grouped) < 2:
        raise ValueError("Need at least 2 distinct time periods to compute a trend forecast.")

    y = grouped["val"].to_numpy(dtype=float)
    x = np.arange(len(y), dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    fitted = slope * x + intercept
    resid_std = float(np.std(y - fitted)) if len(y) > 2 else float(np.std(y) * 0.15)
    resid_std = max(resid_std, abs(float(np.mean(y))) * 0.03, 1e-6)

    safe_horizon = max(3, min(int(horizon or 12), 36))
    last_period = grouped["period"].iloc[-1]

    points: List[Dict[str, Any]] = []
    for i, row in grouped.tail(36).iterrows():
        points.append({
            "period": str(row["period"]),
            "actual": round(float(row["val"]), 2),
            "forecast": None,
            "lower": None,
            "upper": None,
        })

    for step in range(1, safe_horizon + 1):
        future_x = len(y) - 1 + step
        pred = float(slope * future_x + intercept)
        margin = 1.96 * resid_std * np.sqrt(1.0 + step / max(len(y), 1))
        future_period = last_period + step
        points.append({
            "period": str(future_period),
            "actual": None,
            "forecast": round(pred, 2),
            "lower": round(pred - margin, 2),
            "upper": round(pred + margin, 2),
        })

    direction = "upward" if slope > 0 else ("downward" if slope < 0 else "flat")

    # Chronological holdout backtest (last ~20% of periods) for honest accuracy metrics
    backtest_metrics: Optional[Dict[str, Any]] = None
    if len(y) >= 8:
        holdout_n = max(2, int(round(len(y) * 0.2)))
        split_idx = len(y) - holdout_n
        if split_idx >= 3:
            bt_slope, bt_intercept = np.polyfit(x[:split_idx], y[:split_idx], 1)
            bt_pred = bt_slope * x[split_idx:] + bt_intercept
            bt_actual = y[split_idx:]
            err = bt_actual - bt_pred
            mae = float(np.mean(np.abs(err)))
            rmse = float(np.sqrt(np.mean(err ** 2)))
            nonzero = np.abs(bt_actual) > 1e-9
            mape = float(np.mean(np.abs(err[nonzero] / bt_actual[nonzero])) * 100.0) if np.any(nonzero) else None
            backtest_metrics = {
                "holdout_periods": int(holdout_n),
                "mae": round(mae, 4),
                "rmse": round(rmse, 4),
                "mape": round(mape, 2) if mape is not None else None,
            }

    return {
        "date_column": chosen_date,
        "metric_column": chosen_metric,
        "frequency": "Monthly" if freq == "M" else "Daily",
        "horizon": safe_horizon,
        "trend_direction": direction,
        "slope_per_period": round(float(slope), 4),
        "backtest_metrics": backtest_metrics,
        "points": points,
    }
