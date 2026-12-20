import ast
import base64
import contextlib
import io
from typing import Any, Dict, List
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

_FORBIDDEN_MODULES = {
    "os", "sys", "subprocess", "shutil", "socket", "urllib", "requests",
    "httpx", "pathlib", "importlib", "ctypes", "multiprocessing", "threading",
    "pty", "fcntl", "resource", "pickle", "joblib",
}

_FORBIDDEN_CALLS = {
    "eval", "exec", "compile", "__import__", "open", "input", "breakpoint",
    "globals", "locals", "vars", "getattr", "setattr", "delattr",
}


def validate_safe_notebook_ast(code: str) -> None:
    """AST-level sandbox check blocking filesystem, network, and process-execution primitives."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ValueError(f"Python syntax error on line {exc.lineno}: {exc.msg}") from exc

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in _FORBIDDEN_MODULES:
                    raise ValueError(f"Blocked unsafe import '{root}' in notebook sandbox.")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root in _FORBIDDEN_MODULES:
                raise ValueError(f"Blocked unsafe import from '{root}' in notebook sandbox.")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_CALLS:
                raise ValueError(f"Blocked unsafe call '{node.func.id}()' in notebook sandbox.")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                raise ValueError(f"Blocked dunder attribute access '{node.attr}' in notebook sandbox.")


def execute_notebook_cell_safe(code: str, dataset_path: str) -> Dict[str, Any]:
    """
    Executes a validated Python notebook cell against a read-only copy of the session DataFrame,
    capturing stdout, displayed DataFrames, and Matplotlib figures as base64 PNGs.
    """
    validate_safe_notebook_ast(code)

    df = pd.read_csv(dataset_path, low_memory=False)
    plt.close("all")

    stdout_buf = io.StringIO()
    tables: List[Dict[str, Any]] = []

    def _safe_display(obj: Any) -> None:
        if isinstance(obj, pd.DataFrame):
            preview = obj.head(15).fillna("")
            tables.append({
                "columns": [str(c) for c in preview.columns.tolist()],
                "rows": preview.to_dict(orient="records"),
                "total_rows": int(len(obj)),
            })
        elif isinstance(obj, pd.Series):
            preview = obj.head(15).to_frame().fillna("")
            tables.append({
                "columns": [str(c) for c in preview.columns.tolist()],
                "rows": preview.to_dict(orient="records"),
                "total_rows": int(len(obj)),
            })
        else:
            print(obj)

    _ALLOWED_IMPORTS = {
        "pandas", "numpy", "matplotlib", "seaborn", "sklearn", "scipy",
        "math", "statistics", "json", "datetime",
    }

    def _safe_import(name: str, globals=None, locals=None, fromlist=(), level: int = 0):
        root = (name or "").split(".")[0]
        if root not in _ALLOWED_IMPORTS:
            raise ValueError(f"Import '{name}' is not permitted in the notebook sandbox.")
        return __import__(name, globals, locals, fromlist, level)

    safe_builtins = {
        "__import__": _safe_import,
        "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
        "enumerate": enumerate, "float": float, "int": int, "len": len,
        "list": list, "max": max, "min": min, "print": print, "range": range,
        "round": round, "set": set, "sorted": sorted, "str": str, "sum": sum,
        "tuple": tuple, "zip": zip, "isinstance": isinstance,
    }

    env: Dict[str, Any] = {
        "__builtins__": safe_builtins,
        "df": df.copy(),
        "pd": pd,
        "np": np,
        "plt": plt,
        "display": _safe_display,
    }

    with contextlib.redirect_stdout(stdout_buf):
        exec(compile(code, "<datalens_notebook_cell>", "exec"), env, env)

    images: List[str] = []
    for fig_num in plt.get_fignums()[:3]:
        fig = plt.figure(fig_num)
        img_buf = io.BytesIO()
        fig.savefig(img_buf, format="png", dpi=150, bbox_inches="tight", facecolor="#FFFFFF")
        img_buf.seek(0)
        images.append(base64.b64encode(img_buf.read()).decode("ascii"))
    plt.close("all")

    return {
        "status": "success",
        "stdout": stdout_buf.getvalue()[:8000],
        "tables": tables[:3],
        "images": images,
    }


MAX_OUTPUT_CHARS = 10000
DEFAULT_TIMEOUT_SEC = 15


def get_notebook_security_policy() -> Dict[str, Any]:
    """Returns the actual configured notebook execution security controls."""
    return {
        "isolation_mode": "isolated_subprocess_ast",
        "os_container_sandbox": "Not configured (dev subprocess isolation)",
        "network_access": "Restricted (AST-blocked)",
        "filesystem_access": "Restricted (temp working directory + AST-blocked)",
        "env_isolation": "Enabled (secrets & DB credentials stripped)",
        "timeout_sec": DEFAULT_TIMEOUT_SEC,
        "max_output_chars": MAX_OUTPUT_CHARS,
    }


def execute_notebook_cell_isolated(code: str, dataset_path: str, timeout_sec: int = DEFAULT_TIMEOUT_SEC) -> Dict[str, Any]:
    """
    Executes validated notebook code in an isolated Python subprocess with:
    - AST blocklist validation + restricted safe builtins and import allowlist
    - Stripped environment variables (no .env secrets or DB credentials)
    - Dedicated temporary working directory (cleaned up automatically)
    - Hard execution timeout & output-size truncation
    - Lazy Matplotlib loading (fast laptop execution) + table (display()) & PNG capture
    """
    import os
    import sys
    import json
    import time
    import tempfile
    import subprocess
    from app.tools.security import ensure_path_within_roots, get_allowed_data_roots

    validate_safe_notebook_ast(code)
    abs_dataset = ""
    if dataset_path:
        abs_dataset = ensure_path_within_roots(
            dataset_path,
            get_allowed_data_roots(include_models=False, include_temp=True),
        )

    needs_plotting = any(tok in code for tok in ("plt", "matplotlib", "seaborn", ".plot(", "sns."))
    t0 = time.perf_counter()

    with tempfile.TemporaryDirectory() as tmpdir:
        runner_script = os.path.join(tmpdir, "_cell_runner.py")
        script_body = f"""
import base64, contextlib, io, json, os
import numpy as np
import pandas as pd

_NEEDS_PLOTTING = {repr(bool(needs_plotting))}
plt = None
if _NEEDS_PLOTTING:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.close("all")

_DATASET_PATH = {json.dumps(abs_dataset)}
if _DATASET_PATH:
    if _DATASET_PATH.lower().endswith(".parquet"):
        df = pd.read_parquet(_DATASET_PATH)
    else:
        df = pd.read_csv(_DATASET_PATH, low_memory=False)
else:
    df = pd.DataFrame()

buf = io.StringIO()
tables = []

def _safe_display(obj):
    if isinstance(obj, pd.DataFrame):
        preview = obj.head(15).fillna("")
        tables.append({{
            "columns": [str(c) for c in preview.columns.tolist()],
            "rows": preview.to_dict(orient="records"),
            "total_rows": int(len(obj)),
        }})
    elif isinstance(obj, pd.Series):
        preview = obj.head(15).to_frame().fillna("")
        tables.append({{
            "columns": [str(c) for c in preview.columns.tolist()],
            "rows": preview.to_dict(orient="records"),
            "total_rows": int(len(obj)),
        }})
    else:
        print(obj)

_ALLOWED_IMPORTS = {{
    "pandas", "numpy", "matplotlib", "seaborn", "sklearn", "scipy",
    "math", "statistics", "json", "datetime",
}}

def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = (name or "").split(".")[0]
    if root not in _ALLOWED_IMPORTS:
        raise ValueError(f"Import '{{name}}' is not permitted in the notebook sandbox.")
    return __import__(name, globals, locals, fromlist, level)

_SAFE_BUILTINS = {{
    "__import__": _safe_import,
    "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
    "enumerate": enumerate, "float": float, "int": int, "len": len,
    "list": list, "max": max, "min": min, "print": print, "range": range,
    "round": round, "set": set, "sorted": sorted, "str": str, "sum": sum,
    "tuple": tuple, "zip": zip, "isinstance": isinstance,
}}

_env = {{
    "__builtins__": _SAFE_BUILTINS,
    "df": df.copy(),
    "pd": pd,
    "np": np,
    "display": _safe_display,
}}
if plt is not None:
    _env["plt"] = plt

with contextlib.redirect_stdout(buf):
    exec(compile({json.dumps(code)}, "<datalens_cell>", "exec"), _env, _env)

images = []
if plt is not None:
    for fig_num in plt.get_fignums()[:3]:
        fig = plt.figure(fig_num)
        img_buf = io.BytesIO()
        fig.savefig(img_buf, format="png", dpi=150, bbox_inches="tight", facecolor="#FFFFFF")
        img_buf.seek(0)
        images.append(base64.b64encode(img_buf.read()).decode("ascii"))
    plt.close("all")

print("__DATALENS_RESULT__" + json.dumps({{"stdout": buf.getvalue(), "tables": tables[:3], "images": images}}, default=str))
"""
        with open(runner_script, "w", encoding="utf-8") as f:
            f.write(script_body)

        # Strip all secrets/credentials from subprocess environment
        safe_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": os.environ.get("TEMP", ""),
            "TMP": os.environ.get("TMP", ""),
            "MPLBACKEND": "Agg",
            "PYTHONNOUSERSITE": "1",
        }
        try:
            proc = subprocess.run(
                [sys.executable, runner_script],
                cwd=tmpdir,
                env=safe_env,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
        except subprocess.TimeoutExpired:
            err_msg = f"Execution timed out after {timeout_sec}s (process terminated)."
            return {
                "ok": False,
                "status": "error",
                "error": err_msg,
                "warning": err_msg,
                "stdout": "",
                "tables": [],
                "images": [],
                "duration_sec": round(time.perf_counter() - t0, 3),
                "security": get_notebook_security_policy(),
            }

        duration = round(time.perf_counter() - t0, 3)
        if proc.returncode != 0:
            err_text = (proc.stderr or "Execution failed").strip().splitlines()
            concise_err = (err_text[-1] if err_text else "Execution failed")[:500]
            return {
                "ok": False,
                "status": "error",
                "error": concise_err,
                "warning": concise_err,
                "stdout": "",
                "tables": [],
                "images": [],
                "duration_sec": duration,
                "security": get_notebook_security_policy(),
            }

        out_text = ""
        tables: List[Dict[str, Any]] = []
        images: List[str] = []
        marker = "__DATALENS_RESULT__"
        payload_line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith(marker)), None)
        if payload_line:
            try:
                parsed = json.loads(payload_line[len(marker):])
                out_text = str(parsed.get("stdout", ""))
                tables = parsed.get("tables", [])[:3]
                images = parsed.get("images", [])[:3]
            except Exception:
                out_text = proc.stdout
        else:
            out_text = proc.stdout

        truncated = len(out_text) > MAX_OUTPUT_CHARS
        if truncated:
            out_text = out_text[:MAX_OUTPUT_CHARS] + "\n...[Output truncated at 10,000 chars]"

        return {
            "ok": True,
            "status": "success",
            "stdout": out_text,
            "tables": tables,
            "images": images,
            "truncated": truncated,
            "duration_sec": duration,
            "security": get_notebook_security_policy(),
        }
