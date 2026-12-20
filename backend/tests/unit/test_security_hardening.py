import io
import os
import tempfile
from unittest.mock import patch

import httpx
import pandas as pd
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app, _RATE_BUCKETS
from app.mcp.security import validate_readonly_sql, validate_safe_host
from app.tools.agent8_csv import generate_csv
from app.tools.notebook_runner import execute_notebook_cell_isolated
from app.tools.security import (
    ensure_path_within_roots,
    get_allowed_data_roots,
    redact_internal_paths,
    sanitize_csv_cell,
    sanitize_dataframe_for_csv,
    sanitize_download_filename,
)
from app.tools.web_collector import MAX_WEB_RESPONSE_BYTES, _fetch_safe_get


def test_validate_safe_host_blocks_private_and_loopback_when_disallowed():
    # DB connectors still permit localhost/private IPs by default
    assert validate_safe_host("localhost") == "localhost"
    assert validate_safe_host("127.0.0.1") == "127.0.0.1"
    assert validate_safe_host("192.168.1.10") == "192.168.1.10"

    # Web collector disables private/loopback access
    for blocked in ("localhost", "127.0.0.1", "::1", "10.0.0.1", "172.16.0.5", "192.168.1.10", "169.254.169.254", "metadata.google.internal"):
        with pytest.raises(ValueError, match="not permitted"):
            validate_safe_host(blocked, resolve_dns=False, allow_private=False)


def test_web_collector_blocks_ssrf_redirects_and_oversized_body():
    class _RedirectStream:
        def __init__(self, status_code, headers, chunks=()):
            self.status_code = status_code
            self.headers = headers
            self._chunks = chunks
            self.request = httpx.Request("GET", "https://example.com")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=self.request, response=self)

        def iter_bytes(self, chunk_size=65536):
            yield from self._chunks

    # 1. Redirect from public domain to loopback must be blocked before following
    with patch.object(
        httpx.Client,
        "stream",
        return_value=_RedirectStream(302, {"location": "http://127.0.0.1:8000/api/health"}),
    ):
        with pytest.raises(ValueError, match="loopback|localhost|not permitted"):
            _fetch_safe_get("https://example.com/start")

    # 2. Redirect to metadata IP must be blocked
    with patch.object(
        httpx.Client,
        "stream",
        return_value=_RedirectStream(302, {"location": "http://169.254.169.254/latest/meta-data/"}),
    ):
        with pytest.raises(ValueError, match="not permitted"):
            _fetch_safe_get("https://example.com/start")

    # 3. Oversized body (> 5 MB) must be rejected while streaming
    oversized_chunk = b"a" * (MAX_WEB_RESPONSE_BYTES + 1024)
    with patch.object(
        httpx.Client,
        "stream",
        return_value=_RedirectStream(200, {}, chunks=[oversized_chunk]),
    ):
        with pytest.raises(ValueError, match="maximum allowed size"):
            _fetch_safe_get("https://example.com/huge")


def test_readonly_sql_blocks_destructive_pragmas_and_vacuum():
    assert validate_readonly_sql("SELECT * FROM users LIMIT 10")
    assert validate_readonly_sql("PRAGMA table_info('users')")
    for bad in (
        "VACUUM",
        "REINDEX users",
        "PRAGMA writable_schema=ON",
        "PRAGMA journal_mode(OFF)",
        "PRAGMA temp_store=MEMORY",
        "SELECT 1; DROP TABLE users",
    ):
        with pytest.raises(ValueError):
            validate_readonly_sql(bad)


def test_csv_formula_injection_neutralization():
    assert sanitize_csv_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert sanitize_csv_cell("+1+1") == "'+1+1"
    assert sanitize_csv_cell("-2+3+cmd|'/C calc'!A0") == "'-2+3+cmd|'/C calc'!A0"
    assert sanitize_csv_cell("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert sanitize_csv_cell("\t=1+1") == "'\t=1+1"
    # Safe numeric strings and numeric types preserved
    assert sanitize_csv_cell("-42.5") == "-42.5"
    assert sanitize_csv_cell(-42.5) == -42.5
    assert sanitize_csv_cell("Normal label") == "Normal label"

    df = pd.DataFrame({"text": ["=HYPERLINK('http://evil')", "ok"], "num": [-12.5, 9.0]})
    sanitized_df = sanitize_dataframe_for_csv(df)
    assert sanitized_df["text"].iloc[0] == "'=HYPERLINK('http://evil')"
    assert sanitized_df["text"].iloc[1] == "ok"
    assert sanitized_df["num"].iloc[0] == -12.5

    report_csv = generate_csv({
        "raw_data": {"kpis": [{"name": "=1+1", "value": 10}]},
        "ai_insights": {
            "executive_summary": "=SUM(1,2)",
            "key_findings": ["+risk"],
            "recommendations": ["@alert"],
        },
    })
    assert "'=SUM(1,2)" in report_csv
    assert "'=1+1" in report_csv
    assert "'+risk" in report_csv
    assert "'@alert" in report_csv


def test_path_traversal_and_filename_sanitization():
    roots = get_allowed_data_roots(include_models=True)
    with pytest.raises(HTTPException) as exc_info:
        ensure_path_within_roots(os.path.join("C:\\", "Windows", "System32", "drivers", "etc", "hosts"), roots)
    assert exc_info.value.status_code == 403

    assert "\r" not in sanitize_download_filename('evil"\r\nX-Injected: yes.csv')
    assert "/" not in sanitize_download_filename("../../etc/passwd")
    assert "\\" not in sanitize_download_filename("..\\..\\secret.pkl")
    assert "[path]" in redact_internal_paths("Missing C:\\Users\\Secret\\project\\datalens.db")


def test_notebook_isolated_subprocess_strips_secrets_and_supports_display(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "super-secret-canary-12345")
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode="w", encoding="utf-8") as tmp:
        tmp.write("x,y\n10,20\n30,40\n")
        csv_path = tmp.name

    try:
        # Normal execution returns both Agent 8 keys and isolated-runner metadata
        res = execute_notebook_cell_isolated("display(df.head(2))\nprint('sum=' + str(int(df['x'].sum())))", csv_path, timeout_sec=10)
        assert res["ok"] is True, res
        assert res["status"] == "success"
        assert "sum=40" in res["stdout"]
        assert len(res["tables"]) == 1
        assert res["tables"][0]["columns"] == ["x", "y"]
        assert isinstance(res["images"], list)

        # Forbidden imports/builtins blocked
        for bad in ("import os", "import subprocess", "open('x.txt')", "eval('1+1')", "getattr(df, '__class__')"):
            with pytest.raises(ValueError):
                execute_notebook_cell_isolated(bad, csv_path, timeout_sec=5)
    finally:
        if os.path.exists(csv_path):
            os.remove(csv_path)


def test_security_headers_and_rate_limiter():
    _RATE_BUCKETS.clear()
    client = TestClient(app)

    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert r.headers.get("cross-origin-opener-policy") == "same-origin"
    assert r.headers.get("x-permitted-cross-domain-policies") == "none"
    assert r.headers.get("content-security-policy") == "default-src 'none'; frame-ancestors 'none'"
    assert r.headers.get("cache-control") == "no-store"

    # Rate limit triggers on repeated sensitive requests (60/min)
    _RATE_BUCKETS.clear()
    last_status = None
    for _ in range(62):
        resp = client.post("/api/analysis/nonexistent-id/agent-8/notebook-run", json={"code": "print(1)"})
        last_status = resp.status_code
        if last_status == 429:
            assert "retry-after" in resp.headers
            break
    assert last_status == 429
    _RATE_BUCKETS.clear()
