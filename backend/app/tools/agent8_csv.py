import io
import csv
from typing import Dict, Any

from app.tools.security import sanitize_csv_cell


def generate_csv(report_data: Dict[str, Any]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    
    def _write_row(values):
        writer.writerow([sanitize_csv_cell(v) for v in values])

    raw_data = report_data.get("raw_data", {})
    insights = report_data.get("ai_insights", {})
    
    # 1. Executive Summary
    writer.writerow(["=== EXECUTIVE SUMMARY ==="])
    _write_row([insights.get("executive_summary", "")])
    writer.writerow([])
    
    # 2. KPIs
    writer.writerow(["=== KPIs ==="])
    kpis = raw_data.get("kpis", [])
    for kpi in kpis:
        _write_row([kpi["name"], kpi["value"]])
    writer.writerow([])
    
    # 3. Data Quality
    writer.writerow(["=== DATA QUALITY ==="])
    dq = raw_data.get("data_quality", {})
    _write_row(["Score Before", dq.get("score_before")])
    _write_row(["Score After", dq.get("score_after")])
    writer.writerow([])
    
    # 4. ML Results
    ml = raw_data.get("ml_results", {})
    if ml.get("requested"):
        writer.writerow(["=== MACHINE LEARNING ==="])
        _write_row(["Best Model", ml.get("best_model")])
        _write_row(["CV Score", ml.get("cv_score")])
        _write_row(["Train Score", ml.get("train_score")])
        writer.writerow([])
        
    # 5. Key Findings
    writer.writerow(["=== KEY FINDINGS ==="])
    for f in insights.get("key_findings", []):
        _write_row([f])
    writer.writerow([])
    
    # 6. Recommendations
    writer.writerow(["=== RECOMMENDATIONS ==="])
    for r in insights.get("recommendations", []):
        _write_row([r])
        
    return output.getvalue()
