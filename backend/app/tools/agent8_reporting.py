import os
import json
import math
import pandas as pd
import numpy as np
from typing import Dict, Any, List


def clean_json_values(obj: Any) -> Any:
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    elif isinstance(obj, dict):
        return {k: clean_json_values(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [clean_json_values(v) for v in obj]
    elif hasattr(obj, "item"):
        return clean_json_values(obj.item())
    return obj


def truncate_for_prompt(data: Any, max_len: int = 1800) -> str:
    s = str(data)
    if len(s) > max_len:
        return s[:max_len] + "... (truncated)"
    return s


def classify_dataset(df: pd.DataFrame) -> str:
    """Detect if dataset is business/sales or general data science."""
    cols = [c.lower() for c in df.columns]
    business_keywords = [
        "sales", "revenue", "price", "order", "quantity", "customer",
        "product", "region", "invoice", "profit", "discount", "store",
    ]
    matches = sum(1 for k in business_keywords if any(k in c for c in cols))
    return "business" if matches >= 3 else "general"


def generate_chart_data(df: pd.DataFrame, dataset_type: str) -> List[Dict[str, Any]]:
    charts: List[Dict[str, Any]] = []
    num_cols = [c for c in df.select_dtypes(include=[np.number]).columns.tolist() if not pd.api.types.is_bool_dtype(df[c])]
    cat_cols = [c for c in df.columns if c not in num_cols]

    # Detect date column
    date_col = None
    for col in df.columns:
        if "date" in col.lower() or "time" in col.lower():
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                date_col = col
                break
            try:
                parsed = pd.to_datetime(df[col].dropna().head(50), errors="coerce", format="mixed")
                if parsed.notna().mean() >= 0.8:
                    date_col = col
                    break
            except Exception:
                pass

    sales_col = None
    for col in num_cols:
        if any(k in col.lower() for k in ("sales", "revenue", "amount", "profit", "total")):
            sales_col = col
            break

    primary_metric = sales_col if sales_col else (num_cols[0] if num_cols else None)

    # 1. Line Chart (Time Series)
    if date_col and primary_metric:
        try:
            dt_series = pd.to_datetime(df[date_col], errors="coerce")
            tmp = df[[primary_metric]].copy()
            tmp["__period"] = dt_series.dt.to_period("M").astype(str)
            tmp = tmp.dropna(subset=["__period"])
            trend = tmp.groupby("__period", as_index=False)[primary_metric].sum().sort_values("__period")
            trend = trend.rename(columns={"__period": date_col})
            if len(trend) >= 2:
                charts.append({
                    "type": "line",
                    "title": f"{primary_metric} Trend Over Time",
                    "x_axis": date_col,
                    "y_axis": primary_metric,
                    "data": trend.head(24).to_dict(orient="records"),
                })
        except Exception:
            pass

    # 2. Bar Charts (Top Categories by Primary Metric or Frequency)
    for cat in cat_cols[:2]:
        if cat == date_col:
            continue
        nunique = int(df[cat].nunique(dropna=True))
        if 1 < nunique <= 25:
            if primary_metric:
                agg = (
                    df.groupby(cat, as_index=False)[primary_metric]
                    .sum()
                    .sort_values(by=primary_metric, ascending=False)
                    .head(10)
                )
                charts.append({
                    "type": "bar",
                    "title": f"Top {cat} by {primary_metric}",
                    "x_axis": cat,
                    "y_axis": primary_metric,
                    "data": agg.to_dict(orient="records"),
                })
            else:
                vc = df[cat].value_counts().head(10).reset_index()
                vc.columns = [cat, "Count"]
                charts.append({
                    "type": "bar",
                    "title": f"Distribution of {cat}",
                    "x_axis": cat,
                    "y_axis": "Count",
                    "data": vc.to_dict(orient="records"),
                })

    # 3. Scatter Plot (Top Correlated or Primary Numeric Pair)
    if len(num_cols) >= 2:
        sample = df[[num_cols[0], num_cols[1]]].dropna().head(250)
        if not sample.empty:
            charts.append({
                "type": "scatter",
                "title": f"{num_cols[0]} vs {num_cols[1]} Relationship",
                "x_axis": num_cols[0],
                "y_axis": num_cols[1],
                "data": sample.to_dict(orient="records"),
            })

    return charts


def calculate_kpis(df: pd.DataFrame, dataset_type: str) -> List[Dict[str, Any]]:
    kpis: List[Dict[str, Any]] = []
    num_cols = [c for c in df.select_dtypes(include=[np.number]).columns.tolist() if not pd.api.types.is_bool_dtype(df[c])]

    kpis.append({"name": "Total Records", "value": f"{len(df):,}"})
    kpis.append({"name": "Tracked Fields", "value": f"{len(df.columns):,}"})

    if dataset_type == "business":
        for col in num_cols:
            cl = col.lower()
            if "sales" in cl or "revenue" in cl or "amount" in cl:
                kpis.append({"name": f"Total {col}", "value": f"${df[col].sum():,.2f}"})
                kpis.append({"name": f"Avg {col}", "value": f"${df[col].mean():,.2f}"})
            elif "profit" in cl:
                kpis.append({"name": f"Total {col}", "value": f"${df[col].sum():,.2f}"})
            elif "quantity" in cl or "qty" in cl:
                kpis.append({"name": f"Total {col}", "value": f"{df[col].sum():,.0f}"})
            elif "price" in cl:
                kpis.append({"name": f"Avg {col}", "value": f"${df[col].mean():,.2f}"})
    else:
        for col in num_cols[:3]:
            kpis.append({"name": f"Mean {col}", "value": f"{df[col].mean():,.2f}"})

    cat_cols = [c for c in df.columns if c not in num_cols]
    for col in cat_cols:
        cl = col.lower()
        if "customer" in cl or "client" in cl:
            kpis.append({"name": "Unique Customers", "value": f"{df[col].nunique():,}"})
        if "product" in cl or "item" in cl:
            kpis.append({"name": "Unique Products", "value": f"{df[col].nunique():,}"})

    seen = set()
    unique_kpis: List[Dict[str, Any]] = []
    for k in kpis:
        if k["name"] not in seen:
            seen.add(k["name"])
            unique_kpis.append(k)

    return unique_kpis[:6]


def _build_deterministic_insights(raw_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Constructs rich, grounded, human-readable executive findings exclusively from computed
    statistics, data quality audits, anomaly discovery, and AutoML metrics—guaranteeing
    meaningful PowerPoint & PDF reports even without external LLM API keys.
    """
    overview = raw_data.get("dataset_overview", {})
    rows = overview.get("rows", 0)
    cols = overview.get("columns", 0)
    num_cols = overview.get("numerical_columns", [])
    cat_cols = overview.get("categorical_columns", [])
    dq = raw_data.get("data_quality", {})
    stats = raw_data.get("statistics", {})
    ml = raw_data.get("ml_results", {})
    kpis = raw_data.get("kpis", [])
    charts = raw_data.get("charts", [])
    is_biz = raw_data.get("dataset_type") == "business"

    domain_label = "Business Analytics" if is_biz else "Data Science & Predictive Modeling"
    q_before = dq.get("score_before", "N/A")
    q_after = dq.get("score_after", "N/A")

    kpi_highlights = ", ".join(f"{k['name']} = {k['value']}" for k in kpis[:4])
    exec_p1 = (
        f"This {domain_label} briefing evaluates {rows:,} records across {cols} structured fields "
        f"({len(num_cols)} numerical, {len(cat_cols)} categorical). "
        + (f"Core headline indicators include {kpi_highlights}." if kpi_highlights else "")
    )
    exec_p2 = f"Data quality validation moved the health score from {q_before} to {q_after}/100."
    if ml.get("requested") and ml.get("best_model") and ml.get("best_model") != "N/A":
        cv = ml.get("cv_score")
        cv_str = f"{cv * 100:.1f}%" if isinstance(cv, (int, float)) and -1 <= cv <= 1 else f"{cv}"
        exec_p2 += (
            f" Predictive AutoML selected {ml['best_model']} targeting '{ml.get('target') or 'clusters'}' "
            f"with a validated CV score of {cv_str} ({ml.get('status', 'Evaluated')})."
        )

    key_findings: List[str] = []
    for k in kpis[:3]:
        key_findings.append(f"{k['name']} stands at {k['value']}.")

    # Chart leader insights
    for ch in charts:
        cdata = ch.get("data") or []
        if ch.get("type") == "bar" and cdata:
            top_row = cdata[0]
            x_k, y_k = ch.get("x_axis"), ch.get("y_axis")
            total_sum = sum(float(r.get(y_k) or 0) for r in cdata)
            top_v = float(top_row.get(y_k) or 0)
            share_str = f" ({(top_v / total_sum) * 100:.1f}% of top-group volume)" if total_sum > 0 else ""
            key_findings.append(f"In '{ch['title']}', '{top_row.get(x_k)}' leads with {top_v:,.2f}{share_str}.")

    # Correlation insights
    corr_obj = stats.get("correlations") or {}
    pos_corrs = corr_obj.get("strongest_positive") or []
    neg_corrs = corr_obj.get("strongest_negative") or []
    if pos_corrs:
        top_c = pos_corrs[0]
        key_findings.append(
            f"Strongest positive driver: {top_c['feature_a']} and {top_c['feature_b']} (r = {top_c['correlation']})."
        )
    if neg_corrs:
        top_n = neg_corrs[0]
        key_findings.append(
            f"Strongest inverse relationship: {top_n['feature_a']} vs. {top_n['feature_b']} (r = {top_n['correlation']})."
        )

    # Discovery insights
    disc = stats.get("discovery") or {}
    anom = disc.get("multivariate_anomalies") or {}
    if anom.get("total_flagged", 0) > 0:
        key_findings.append(
            f"Multivariate Isolation Forest flagged {anom['total_flagged']} anomalous records ({anom.get('anomaly_rate_pct', 0)}% of scanned rows)."
        )
    rules = disc.get("pattern_rules") or []
    if rules:
        key_findings.append(rules[0].get("summary", ""))

    dq_insights: List[str] = [
        f"Data health score tracked at {q_after}/100 (baseline {q_before}/100).",
    ]
    if dq.get("missing_values_handled"):
        dq_insights.append("Missing cells were safely imputed/resolved before statistical modeling.")
    if dq.get("duplicates_handled"):
        dq_insights.append("Duplicate records were deduplicated to avoid skewed aggregations and leakage.")
    dims = dq.get("dimensions") or {}
    if dims:
        low_dims = [f"{k.replace('_', ' ').title()} ({v}%)" for k, v in dims.items() if isinstance(v, (int, float)) and v < 90]
        if low_dims:
            dq_insights.append("Dimensions needing monitoring: " + ", ".join(low_dims) + ".")
        else:
            dq_insights.append("All 5 quality dimensions (Completeness, Uniqueness, Validity, Consistency, ML Readiness) exceed 90%.")

    stat_insights: List[str] = []
    sig_tests = [t for t in (stats.get("hypothesis_tests") or []) if t.get("significant")]
    for t in sig_tests[:3]:
        p_txt = "< 0.001" if float(t.get("p_value", 1)) < 0.001 else f"{float(t.get('p_value', 1)):.4f}"
        stat_insights.append(f"{t.get('test_name')} on {t.get('variables')}: p = {p_txt} — {t.get('interpretation')}")
    if not stat_insights and (pos_corrs or neg_corrs):
        stat_insights.append(f"Correlation scan identified {len(pos_corrs)} strong positive and {len(neg_corrs)} strong inverse pairs.")
    if not stat_insights:
        stat_insights.append("Descriptive statistics and correlation checks completed across all numerical variables.")

    ml_insights: List[str] = []
    if ml.get("requested"):
        ml_insights.append(
            f"Champion model: {ml.get('best_model')} ({ml.get('status')}) evaluated across candidate architectures."
        )
        feats = ml.get("feature_importance") or []
        if feats:
            top3 = ", ".join(f"{f['feature']} ({f.get('percentage', round(f['importance'] * 100, 1))}%)" for f in feats[:3])
            ml_insights.append(f"Top predictive feature drivers: {top3}.")
        if ml.get("retrain_triggered"):
            ml_insights.append("Automated 3-stage Auto-Retrain recovery improved cross-validation generalization cleanly.")

    recommendations: List[str] = [
        "Focus operational decisions on the leading segment & top feature drivers highlighted in KPI and XAI rankings.",
        "Review flagged multivariate anomalies prior to automated policy or pricing triggers.",
    ]
    if ml.get("requested"):
        recommendations.append("Use Batch CSV Scoring & PSI/KS Drift Monitoring in Agent 7 on incoming production batches.")
    else:
        recommendations.append("Run Agent 6 & Agent 7 AutoML on a chosen target column to unlock predictive scoring and drift alerts.")
    recommendations.append("Archive the exported Python/JSON transformation recipe from Lineage & Audit for repeatable reporting.")

    conclusion = (
        f"Overall analysis confirms strong analytical readiness ({q_after}/100 quality) across {rows:,} records. "
        "Combining KPI performance benchmarks, statistical significance, and audited ML drivers provides an actionable, reproducible foundation for decision-making."
    )

    return {
        "executive_summary": f"{exec_p1}\n\n{exec_p2}",
        "key_findings": [f for f in key_findings if f][:6],
        "data_quality_insights": dq_insights,
        "statistical_insights": stat_insights,
        "ml_insights": ml_insights,
        "recommendations": recommendations[:5],
        "conclusion": conclusion,
    }


def generate_agent8_report_data(session_data: Dict[str, Any]) -> Dict[str, Any]:
    dataset_path = session_data.get("dataset_path")

    df = pd.DataFrame()
    if dataset_path and os.path.exists(dataset_path):
        try:
            df = pd.read_csv(dataset_path, low_memory=False)
        except Exception:
            pass

    dataset_type = classify_dataset(df) if not df.empty else "general"
    kpis = calculate_kpis(df, dataset_type) if not df.empty else []
    charts = generate_chart_data(df, dataset_type) if not df.empty else []

    num_cols = [c for c in df.select_dtypes(include=[np.number]).columns.tolist() if not pd.api.types.is_bool_dtype(df[c])] if not df.empty else []
    cat_cols = [c for c in df.columns if c not in num_cols] if not df.empty else []
    dataset_overview = {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "numerical_columns": num_cols,
        "categorical_columns": cat_cols,
    }

    a2_state = session_data.get("agent2_state", {})
    a4_state = session_data.get("agent4_state", {})
    a6_state = session_data.get("agent6_state", {})
    a7_state = session_data.get("agent7_state", {})

    initial_report = a2_state.get("initial_report") or {}
    current_report = a2_state.get("current_report") or {}
    initial_issues = initial_report.get("issues") or {}
    current_issues = current_report.get("issues") or {}

    missing_handled = (
        initial_issues.get("total_missing", 0) > current_issues.get("total_missing", 0)
        or bool(a2_state.get("missing_summary"))
    )
    duplicates_handled = (
        initial_issues.get("duplicates", 0) > current_issues.get("duplicates", 0)
        or a2_state.get("duplicates_removed", 0) > 0
    )

    data_quality = {
        "score_before": initial_report.get("score", a2_state.get("score_before", "N/A")),
        "score_after": current_report.get("score", a2_state.get("score_after", "N/A")),
        "missing_before": initial_issues.get("total_missing", 0),
        "missing_after": current_issues.get("total_missing", 0),
        "duplicates_before": initial_issues.get("duplicates", 0),
        "duplicates_after": current_issues.get("duplicates", 0),
        "missing_handled": missing_handled,
        "missing_values_handled": missing_handled,
        "duplicates_handled": duplicates_handled,
        "dimensions": current_report.get("dimensions") or initial_report.get("dimensions") or {},
    }

    statistics = {
        "correlations": a4_state.get("correlations", {}),
        "descriptive": (a4_state.get("descriptive") or [])[:8],
        "hypothesis_tests": (a4_state.get("hypothesis_tests") or [])[:8],
        "discovery": a4_state.get("discovery") or {},
    }

    if a6_state and a7_state and a7_state.get("trained_models"):
        best_model = a7_state.get("best_model") or {}
        trained_models = a7_state.get("trained_models") or []
        ml_results = {
            "requested": True,
            "learning_type": a7_state.get("learning_type") or a6_state.get("learning_type") or "supervised",
            "problem_type": a7_state.get("problem_type") or "classification",
            "target": a6_state.get("target"),
            "best_model": best_model.get("name", "N/A"),
            "cv_score": best_model.get("cv_score"),
            "train_score": best_model.get("main_score"),
            "generalization_gap": best_model.get("generalization_gap"),
            "status": best_model.get("status", "Unknown"),
            "metrics": best_model.get("metrics", {}),
            "feature_importance": best_model.get("feature_importances") or best_model.get("feature_importance") or [],
            "retrain_triggered": bool(a7_state.get("retrain_triggered", False)),
            "retrain_notes": a7_state.get("retrain_notes", []),
            "models_summary": [
                {
                    "name": m.get("name"),
                    "train_score": m.get("main_score"),
                    "cv_score": m.get("cv_score"),
                    "gap": m.get("generalization_gap"),
                    "status": m.get("status"),
                }
                for m in trained_models[:6]
            ],
        }
    else:
        ml_results = {"requested": False}

    raw_data = clean_json_values({
        "dataset_type": dataset_type,
        "dataset_overview": dataset_overview,
        "kpis": kpis,
        "charts": charts,
        "data_quality": data_quality,
        "statistics": statistics,
        "ml_results": ml_results,
    })

    # Always generate deterministic grounded baseline insights so slides are rich even without LLM
    ai_insights = _build_deterministic_insights(raw_data)

    system_prompt = f"""You are DataLens AI Agent 8, an expert Management Consultant and Principal Data Scientist.
Your job is to craft executive-ready presentation insights based EXCLUSIVELY on the provided computed results.
Dataset Type Detected: {dataset_type.upper()} ANALYTICS

CRITICAL RULES:
- Never invent statistics, ML scores, correlations, p-values, or feature importance.
- Be concrete, concise, business-oriented ("What happened" + "So what").
- If ML was not requested, do not invent ML insights.
- Output ONLY valid JSON matching the schema below.

EXPECTED JSON SCHEMA:
{{
  "executive_summary": "2 concise, crisp executive paragraphs highlighting scale, core KPIs, quality gain, and key model/statistical outcomes.",
  "key_findings": ["specific data-backed finding 1", "specific data-backed finding 2", "..."],
  "data_quality_insights": ["insight 1"],
  "statistical_insights": ["insight 1"],
  "ml_insights": ["insight 1"],
  "recommendations": ["concrete action 1", "concrete action 2"],
  "conclusion": "A sharp 2-sentence final executive takeaway."
}}
"""

    prompt_payload = f"""
Dataset Overview: {truncate_for_prompt(dataset_overview, 500)}
KPIs: {truncate_for_prompt(kpis, 800)}
Data Quality: {truncate_for_prompt(data_quality, 600)}
Statistics & Discovery: {truncate_for_prompt(statistics, 1200)}
ML Results: {truncate_for_prompt(ml_results, 1000)}
Generate the executive JSON insights now.
"""

    from app.tools.llm_client import call_llm_sync, is_llm_available

    if is_llm_available():
        try:
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt_payload},
            ]
            content = call_llm_sync(
                messages=messages,
                temperature=0.1,
                response_format={"type": "json_object"},
                timeout=30.0,
            )
            parsed_insights = json.loads(content)
            for k, v in parsed_insights.items():
                if v:
                    ai_insights[k] = v
        except Exception as e:
            print(f"Agent 8 LLM API Error (using grounded deterministic insights): {e}")

    return {
        "raw_data": raw_data,
        "ai_insights": ai_insights,
    }
