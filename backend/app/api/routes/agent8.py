from typing import Optional
from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel
import json

from app.database.database import get_db
from app.models.dataset import AnalysisSession
from app.api.deps import get_authorized_session
from app.tools.audit import record_audit_event, verify_llm_numbers
from app.tools.agent8_reporting import generate_agent8_report_data
from app.tools.llm_client import call_llm_sync, call_llm_sync_with_meta, is_llm_available, list_llm_providers
from app.tools.security import ensure_path_within_roots, get_allowed_data_roots, safe_internal_error

router = APIRouter()


class Agent8ChatRequest(BaseModel):
    message: str


class NotebookChatRequest(BaseModel):
    message: str
    provider: Optional[str] = "auto"
    cell_type: Optional[str] = "code"


class NotebookRunRequest(BaseModel):
    code: str


@router.get("/llm-providers")
async def get_available_llm_providers():
    """Returns safe AI model/provider options for the Notebook AI Copilot."""
    return {"providers": list_llm_providers()}


@router.post("/{session_id}/agent-8/run")
def agent8_run(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):

    a2_state = json.loads(session.agent2_state_json) if session.agent2_state_json else {}
    dataset_path = a2_state.get("current_path", session.combined_dataset_path)

    session_data = {
        "dataset_path": dataset_path,
        "agent2_state": a2_state,
        "agent4_state": json.loads(session.agent4_state_json) if session.agent4_state_json else {},
        "agent6_state": json.loads(session.agent6_state_json) if session.agent6_state_json else {},
        "agent7_state": json.loads(session.agent7_state_json) if session.agent7_state_json else {},
    }

    final_state = generate_agent8_report_data(session_data)
    final_state["ai_verification"] = verify_llm_numbers(
        json.dumps(final_state.get("ai_insights", {})),
        final_state.get("raw_data", {}),
    )
    session.agent8_state_json = json.dumps(final_state)
    db.commit()

    record_audit_event(
        db, session_id, "agent-8", "report_generated", "completed",
        details={"ai_verified": final_state["ai_verification"]["verified"]},
    )

    return {"status": "success"}


@router.get("/{session_id}/agent-8/result")
async def agent8_result(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):
    if not session.agent8_state_json:
        raise HTTPException(status_code=404, detail="Agent 8 state not found.")

    return json.loads(session.agent8_state_json)


@router.get("/{session_id}/agent-8/download")
async def agent8_download(
    session_id: str,
    format: str = "md",
    session: AnalysisSession = Depends(get_authorized_session),
):
    if not session.agent8_state_json:
        raise HTTPException(status_code=404, detail="Agent 8 state not found.")

    state = json.loads(session.agent8_state_json)
    filename_base = f"DataLens_AI_Report_{session_id[:8]}"

    try:
        if format == "pptx":
            from app.tools.agent8_ppt import generate_pptx
            ppt_io = generate_pptx(state)
            headers = {"Content-Disposition": f"attachment; filename={filename_base}.pptx"}
            return StreamingResponse(
                ppt_io,
                media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                headers=headers,
            )
        elif format == "pdf":
            from app.tools.agent8_pdf import generate_pdf
            pdf_io = generate_pdf(state)
            headers = {"Content-Disposition": f"attachment; filename={filename_base}.pdf"}
            return StreamingResponse(pdf_io, media_type="application/pdf", headers=headers)
        elif format == "ipynb":
            from app.tools.agent8_notebook import generate_notebook
            nb_io = generate_notebook(state)
            headers = {"Content-Disposition": f"attachment; filename={filename_base}.ipynb"}
            return StreamingResponse(nb_io, media_type="application/x-ipynb+json", headers=headers)
        elif format == "csv":
            from app.tools.agent8_csv import generate_csv
            csv_str = generate_csv(state)
            headers = {"Content-Disposition": f"attachment; filename={filename_base}.csv"}
            return PlainTextResponse(content=csv_str, media_type="text/csv", headers=headers)
        else:
            from app.tools.report_generator import generate_markdown_report
            markdown_content = generate_markdown_report(state)
            headers = {"Content-Disposition": f"attachment; filename={filename_base}.md"}
            return PlainTextResponse(content=markdown_content, headers=headers)
    except Exception as e:
        raise safe_internal_error(e, f"Failed to generate {format.upper()} report")


@router.post("/{session_id}/agent-8/chat")
def agent8_chat(
    session_id: str,
    request: Agent8ChatRequest,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    if not session.agent8_state_json:
        raise HTTPException(status_code=404, detail="Agent 8 state not found.")

    state = json.loads(session.agent8_state_json)
    if "custom_slides" not in state:
        state["custom_slides"] = []

    system_prompt = """You are DataLens AI, a specialized data analytics assistant. 
The user is asking you to generate a new slide for their final PowerPoint report based on the dataset you just analyzed.
You must output a JSON object representing the slide.

EXPECTED JSON SCHEMA:
{
  "title": "A short, punchy slide title",
  "content": ["Bullet point 1", "Bullet point 2"]
}
"""

    try:
        if not is_llm_available():
            raise HTTPException(status_code=500, detail="No LLM API keys configured.")

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"User Request: {request.message}\nGenerate the slide JSON now."},
        ]

        content = call_llm_sync(
            messages=messages,
            temperature=0.3,
            response_format={"type": "json_object"},
            timeout=30.0,
        )
        parsed_slide = json.loads(content)
        state["custom_slides"].append(parsed_slide)
        session.agent8_state_json = json.dumps(state)
        db.commit()

        return {"status": "success", "new_slide": parsed_slide, "custom_slides_count": len(state["custom_slides"])}
    except HTTPException:
        raise
    except Exception as e:
        raise safe_internal_error(e, "AI Chat failed")


@router.post("/{session_id}/agent-8/notebook-chat")
def agent8_notebook_chat(
    session_id: str,
    request: NotebookChatRequest,
    session: AnalysisSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
):
    """Generates a Python/Markdown Jupyter Notebook cell using the user-selected AI provider/model."""
    if not session.agent8_state_json:
        raise HTTPException(status_code=404, detail="Agent 8 state not found.")

    state = json.loads(session.agent8_state_json)
    cells = state.setdefault("custom_notebook_cells", [])
    raw_data = state.get("raw_data", {})
    overview = raw_data.get("dataset_overview", {})
    num_cols = overview.get("numerical_columns", [])
    cat_cols = overview.get("categorical_columns", [])
    ml = raw_data.get("ml_results", {})

    provider_used = request.provider or "auto"
    model_used = "deterministic-template"

    if is_llm_available():
        system_prompt = (
            "You are DataLens AI Notebook Copilot, an expert Python Data Scientist.\n"
            "Generate a clean, well-commented Jupyter Notebook cell answering the user's request based on the dataset schema.\n"
            "Use `df` (already loaded as a pandas DataFrame), `pandas`, `numpy`, `matplotlib.pyplot`, or `scikit-learn`.\n"
            "Output ONLY valid JSON:\n"
            '{"title": "Short cell title", "explanation": "1-2 sentence explanation", "cell_type": "code", "code": "# python code here"}'
        )
        context_msg = (
            f"Numerical columns: {num_cols[:12]}\n"
            f"Categorical columns: {cat_cols[:12]}\n"
            f"ML Target: {ml.get('target')}, Best Model: {ml.get('best_model')}\n"
            f"User request: {request.message}"
        )
        try:
            content, provider_used, model_used = call_llm_sync_with_meta(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": context_msg},
                ],
                temperature=0.2,
                response_format={"type": "json_object"},
                timeout=30.0,
                preferred_provider=request.provider,
            )
            parsed = json.loads(content)
            cell_obj = {
                "title": str(parsed.get("title") or "AI Analysis Cell"),
                "explanation": str(parsed.get("explanation") or "Generated from notebook copilot."),
                "cell_type": "markdown" if parsed.get("cell_type") == "markdown" else "code",
                "code": str(parsed.get("code") or ""),
                "provider": provider_used,
                "model": model_used,
            }
        except Exception:
            cell_obj = None
    else:
        cell_obj = None

    if cell_obj is None:
        first_num = num_cols[0] if num_cols else "value"
        first_cat = cat_cols[0] if cat_cols else None
        if first_cat and num_cols:
            code = (
                f"# Analysis for: {request.message}\n"
                f"summary = df.groupby({json.dumps(first_cat)})[{json.dumps(first_num)}].agg(['count', 'mean', 'sum']).sort_values('sum', ascending=False)\n"
                f"display(summary.head(10))\n"
                f"summary['sum'].head(10).plot(kind='barh', title='Top {first_cat} by {first_num}')\n"
                "plt.tight_layout()\nplt.show()"
            )
        else:
            code = (
                f"# Analysis for: {request.message}\n"
                "display(df.describe().T)\n"
                "print('Null counts:', df.isna().sum().to_dict())"
            )
        cell_obj = {
            "title": "Data Exploration Cell",
            "explanation": "Deterministic Python notebook cell tailored to your dataset columns.",
            "cell_type": "code",
            "code": code,
            "provider": provider_used,
            "model": model_used,
        }

    cells.append(cell_obj)
    session.agent8_state_json = json.dumps(state)
    db.commit()

    return {
        "status": "success",
        "cell": cell_obj,
        "provider_used": provider_used,
        "model_used": model_used,
        "total_custom_cells": len(cells),
    }


@router.get("/{session_id}/agent-8/snapshot")
async def agent8_shareable_snapshot(
    session_id: str,
    session: AnalysisSession = Depends(get_authorized_session),
):
    """Returns a sanitized read-only executive snapshot suitable for stakeholder sharing."""
    if not session.agent8_state_json:
        raise HTTPException(status_code=404, detail="Agent 8 report not yet generated.")
    state = json.loads(session.agent8_state_json)
    raw = state.get("raw_data", {})
    insights = state.get("ai_insights", {})
    return {
        "session_id": session_id,
        "dataset_type": raw.get("dataset_type", "general"),
        "dataset_overview": raw.get("dataset_overview", {}),
        "kpis": raw.get("kpis", []),
        "data_quality": {
            "score_before": (raw.get("data_quality") or {}).get("score_before"),
            "score_after": (raw.get("data_quality") or {}).get("score_after"),
        },
        "ml_summary": {
            "best_model": (raw.get("ml_results") or {}).get("best_model"),
            "cv_score": (raw.get("ml_results") or {}).get("cv_score"),
            "status": (raw.get("ml_results") or {}).get("status"),
        },
        "executive_summary": insights.get("executive_summary", ""),
        "key_findings": insights.get("key_findings", []),
        "recommendations": insights.get("recommendations", []),
        "conclusion": insights.get("conclusion", ""),
    }


@router.post("/{session_id}/agent-8/notebook-run")
def agent8_notebook_run(
    session_id: str,
    request: NotebookRunRequest,
    session: AnalysisSession = Depends(get_authorized_session),
):
    """Executes a Python notebook cell in an isolated subprocess with AST checks, stripped env, and timeout."""
    import os
    from app.tools.notebook_runner import execute_notebook_cell_isolated
    from app.tools.security import redact_internal_paths

    a2_state = json.loads(session.agent2_state_json) if session.agent2_state_json else {}
    dataset_path = a2_state.get("current_path", session.combined_dataset_path)
    if not dataset_path or not os.path.exists(dataset_path):
        raise HTTPException(status_code=400, detail="Dataset file not found for notebook execution.")

    safe_dataset_path = ensure_path_within_roots(dataset_path, get_allowed_data_roots(include_models=False))

    try:
        return execute_notebook_cell_isolated(request.code, safe_dataset_path)
    except ValueError as ve:
        return {"status": "warning", "ok": False, "warning": str(ve), "stdout": "", "tables": [], "images": []}
    except Exception as exc:
        return {
            "status": "error",
            "ok": False,
            "warning": f"Runtime error: {redact_internal_paths(str(exc))}",
            "stdout": "",
            "tables": [],
            "images": [],
        }
