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
