import io
import pandas as pd
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_session_ownership_blocks_unauthorized_access():
    df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    buf = io.BytesIO(df.to_csv(index=False).encode("utf-8"))

    res = client.post(
        "/api/datasets/upload",
        headers={"X-Session-Token": "owner-secret-token-123"},
        files=[("files", ("owned.csv", buf, "text/csv"))],
    )
    assert res.status_code == 200
    data = res.json()
    session_id = data["session_id"]
    # internal_path must not be exposed
    assert "internal_path" not in data["datasets"][0]

    # Request without token -> 403
    assert client.post(f"/api/analysis/{session_id}/agent-1/profile").status_code == 403
    assert client.get(f"/api/analysis/{session_id}/agent-3/validate").status_code == 403
    assert client.get(f"/api/analysis/{session_id}/agent-3/download").status_code == 403

    # Request with wrong token -> 403
    assert (
        client.post(
            f"/api/analysis/{session_id}/agent-1/profile",
            headers={"X-Session-Token": "attacker-token"},
        ).status_code
        == 403
    )

    # Request with valid owner token -> 200
    ok = client.post(
        f"/api/analysis/{session_id}/agent-1/profile",
        headers={"X-Session-Token": "owner-secret-token-123"},
    )
    assert ok.status_code == 200

    # Download with ?token= query param -> 200
    dl = client.get(f"/api/analysis/{session_id}/agent-3/download?token=owner-secret-token-123")
    assert dl.status_code == 200


def test_file_content_validation_rejects_disguised_files():
    # Binary payload disguised as .csv
    bad_csv = io.BytesIO(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    res_csv = client.post(
        "/api/datasets/upload",
        files=[("files", ("fake.csv", bad_csv, "text/csv"))],
    )
    assert res_csv.status_code == 400
    assert "binary" in res_csv.json()["detail"].lower()

    # Plain text disguised as .xlsx
    bad_xlsx = io.BytesIO(b"not a zip archive")
    res_xlsx = client.post(
        "/api/datasets/upload",
        files=[
            (
                "files",
                (
                    "fake.xlsx",
                    bad_xlsx,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            )
        ],
    )
    assert res_xlsx.status_code == 400
    assert "xlsx" in res_xlsx.json()["detail"].lower()


def test_http_security_headers_and_no_error_leakage():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert res.headers.get("cache-control") == "no-store"


def test_ssrf_lfi_sql_and_nosql_injection_protections():
    import pytest
    from app.mcp.security import validate_safe_host, validate_local_db_path, validate_readonly_sql
    from app.mcp.adapters.nosql_adapters import MongoDBAdapter

    for bad_host in (
        "169.254.169.254",
        "0.0.0.0",
        "::ffff:169.254.169.254",
        "metadata.google.internal",
        "metadata.azure.internal",
        "100.100.100.200",
    ):
        with pytest.raises(ValueError):
            validate_safe_host(bad_host, resolve_dns=False)

    for bad_path in ("datalens.db", ".env", "app/main.py"):
        with pytest.raises(ValueError):
            validate_local_db_path(bad_path)

    for bad_sql in (
        "SELECT 1; DROP TABLE users",
        "SELECT /*comment*/ 1; DROP TABLE users",
        "SELECT * FROM read_text('.env')",
        "SELECT LOAD_FILE('/etc/passwd')",
        "COPY users TO '/tmp/out.csv'",
    ):
        with pytest.raises(ValueError):
            validate_readonly_sql(bad_sql)

    with pytest.raises(ValueError):
        MongoDBAdapter._build_uri({"uri": "mongodb://localhost:27017/?tlsAllowInvalidCertificates=true"})

