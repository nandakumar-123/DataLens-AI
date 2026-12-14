import io
import json
from typing import Any, Dict, List


def _md_cell(text: str) -> Dict[str, Any]:
    lines = [line + "\n" for line in str(text).splitlines()]
    if lines:
        lines[-1] = lines[-1].rstrip("\n")
    return {
        "cell_type": "markdown",
        "metadata": {},
        "source": lines,
    }


def _code_cell(code: str) -> Dict[str, Any]:
    lines = [line + "\n" for line in str(code).splitlines()]
    if lines:
        lines[-1] = lines[-1].rstrip("\n")
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": lines,
    }


def generate_notebook(report_data: Dict[str, Any]) -> io.BytesIO:
    """Generates a reproducible Jupyter Notebook (.ipynb, nbformat 4.5) from Agent 8 state."""
    raw_data = report_data.get("raw_data", {})
    insights = report_data.get("ai_insights", {})
    overview = raw_data.get("dataset_overview", {})
    dq = raw_data.get("data_quality", {})
    kpis = raw_data.get("kpis", [])
    ml = raw_data.get("ml_results", {})

    dataset_type = str(raw_data.get("dataset_type", "general")).upper()
    kpi_md = "\n".join(f"- **{k['name']}**: {k['value']}" for k in kpis) or "- No KPIs computed"
    findings_md = "\n".join(f"- {f}" for f in insights.get("key_findings", [])) or "- See analysis cells below."
    recs_md = "\n".join(f"- {r}" for r in insights.get("recommendations", [])) or "- Continue monitoring."

    cells: List[Dict[str, Any]] = [
        _md_cell(
            f"# DataLens AI — {dataset_type} Reproducible Notebook\n\n"
            f"**Dataset Dimensions:** {overview.get('rows', 0):,} rows × {overview.get('columns', 0)} columns  \n"
            f"**Data Quality Health Score:** {dq.get('score_before', 'N/A')} → {dq.get('score_after', 'N/A')}/100\n\n"
            f"## Executive Summary\n{insights.get('executive_summary', '')}\n\n"
            f"## Headline KPIs\n{kpi_md}"
        ),
        _code_cell(
            "import pandas as pd\n"
            "import numpy as np\n"
            "import matplotlib.pyplot as plt\n\n"
            "# Replace with your exported DataLens CSV path\n"
            "DATASET_PATH = 'datalens_cleaned_dataset.csv'\n"
            "df = pd.read_csv(DATASET_PATH)\n"
            "print('Shape:', df.shape)\n"
            "df.head()"
        ),
        _md_cell("## 1. Exploratory Statistics & Missing Value Audit"),
        _code_cell(
            "display(df.describe(include='all').T)\n"
            "missing = df.isna().sum()\n"
            "print('Missing values per column:')\n"
            "print(missing[missing > 0])"
        ),
        _md_cell("## 2. Correlation Matrix"),
        _code_cell(
            "num_df = df.select_dtypes(include=[np.number])\n"
            "if num_df.shape[1] >= 2:\n"
            "    corr = num_df.corr()\n"
            "    fig, ax = plt.subplots(figsize=(7, 5))\n"
            "    cax = ax.matshow(corr, cmap='coolwarm')\n"
            "    fig.colorbar(cax)\n"
            "    ax.set_xticks(range(len(corr.columns)))\n"
            "    ax.set_yticks(range(len(corr.columns)))\n"
            "    ax.set_xticklabels(corr.columns, rotation=45, ha='left')\n"
            "    ax.set_yticklabels(corr.columns)\n"
            "    plt.title('Feature Correlation Matrix')\n"
            "    plt.tight_layout()\n"
            "    plt.show()"
        ),
    ]

    if ml.get("requested"):
        target_col = ml.get("target")
        best_model = ml.get("best_model", "Model")
        cv_score = ml.get("cv_score")
        feats = [f.get("feature") for f in (ml.get("feature_importance") or []) if f.get("feature")]
        cells.append(
            _md_cell(
                f"## 3. AutoML Summary\n"
                f"- **Problem Type:** {ml.get('problem_type', 'supervised')}\n"
                f"- **Target:** `{target_col}`\n"
                f"- **Champion Model:** {best_model}\n"
                f"- **CV Score:** {cv_score}\n"
                f"- **Status:** {ml.get('status')}"
            )
        )
        cells.append(
            _code_cell(
                "from sklearn.model_selection import train_test_split, cross_val_score\n"
                "from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor\n\n"
                f"TARGET = {json.dumps(target_col)}\n"
                f"TOP_FEATURES = {json.dumps(feats)}\n"
                "if TARGET and TARGET in df.columns:\n"
                "    X = pd.get_dummies(df.drop(columns=[TARGET]), drop_first=True)\n"
                "    y = df[TARGET]\n"
                "    print('Prepared features:', X.shape)"
            )
        )

    cells.append(
        _md_cell(
            f"## 4. Key Findings & Recommendations\n\n"
            f"### Key Findings\n{findings_md}\n\n"
            f"### Actionable Recommendations\n{recs_md}\n\n"
            f"### Conclusion\n{insights.get('conclusion', '')}"
        )
    )

    for custom_cell in report_data.get("custom_notebook_cells", []) or []:
        ctitle = custom_cell.get("title") or "AI Notebook Cell"
        cexpl = custom_cell.get("explanation") or ""
        ctype = custom_cell.get("cell_type") or "code"
        ccode = custom_cell.get("code") or ""
        if ctitle or cexpl:
            cells.append(_md_cell(f"### {ctitle}\n\n{cexpl}".strip()))
        if ccode:
            cells.append(_code_cell(ccode) if ctype == "code" else _md_cell(ccode))

    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {
                "name": "python",
                "version": "3.11",
            },
        },
        "cells": cells,
    }

    buf = io.BytesIO(json.dumps(nb, indent=2).encode("utf-8"))
    buf.seek(0)
    return buf
