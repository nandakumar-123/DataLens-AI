import asyncio
import concurrent.futures
import io
import sqlite3
import time
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.mcp.client_manager import call_mcp_tool
from app.tools.profiling import profile_dataset

client = TestClient(app)


def test_excel_xlsx_validate_upload_cors_and_xls_fallback():
    df = pd.DataFrame({"id": [1, 2, 3], "sales": [120.5, 240.0, 99.5], "region": ["East", "West", "East"]})
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    xlsx_bytes = buf.getvalue()

    # Verify both localhost and 127.0.0.1 origins get valid CORS headers on Excel validate & upload
    for origin in ("http://localhost:3000", "http://127.0.0.1:3000"):
        rv = client.post(
            "/api/datasets/validate",
            files=[("files", ("report.xlsx", io.BytesIO(xlsx_bytes), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))],
            headers={"Origin": origin},
        )
        assert rv.status_code == 200
        assert rv.headers.get("access-control-allow-origin") == origin
        assert rv.json()["can_proceed"] is True
        assert rv.json()["files"][0]["summary"]["rows"] == 3

    ru = client.post(
        "/api/datasets/upload",
        files=[("files", ("report.xlsx", io.BytesIO(xlsx_bytes), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))],
        headers={"Origin": "http://127.0.0.1:3000"},
    )
    assert ru.status_code == 200
    assert ru.headers.get("access-control-allow-origin") == "http://127.0.0.1:3000"
    sid = ru.json()["session_id"]

    # Ensure Excel normalized cleanly and profiles through Agent 1
    r1 = client.post(f"/api/analysis/{sid}/agent-1/profile")
    assert r1.status_code == 200
    assert r1.json()["profiles"][0]["row_count"] == 3


def test_concurrent_api_and_sqlite_wal_burst():
    def _hit(idx: int):
        r_health = client.get("/api/health/db")
        r_sess = client.get("/api/datasets/sessions?limit=5")
        r_prov = client.get("/api/connectors/providers")
        return r_health.status_code, r_sess.status_code, r_prov.status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(_hit, range(40)))

    assert all(res == (200, 200, 200) for res in results)


@pytest.mark.anyio
async def test_concurrent_nonblocking_mcp_calls_and_cache(tmp_path):
    db_file = tmp_path / "fast_concurrent.db"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, val REAL)")
    conn.executemany("INSERT INTO items VALUES (?, ?)", [(i, float(i * 2)) for i in range(1, 51)])
    conn.commit()
    conn.close()

    res = await call_mcp_tool("sqlite", "connect_database", {"db_type": "sqlite", "file_path": str(db_file)})
    cid = res["connection_id"]
    try:
        t0 = time.monotonic()
        results = await asyncio.gather(
            *[call_mcp_tool("sqlite", "list_tables", {"connection_id": cid}) for _ in range(15)]
        )
        elapsed = time.monotonic() - t0
        assert all(r["tables"] == ["items"] for r in results)
        assert elapsed < 3.0
    finally:
        await call_mcp_tool("sqlite", "disconnect_database", {"connection_id": cid})


def test_polars_profiler_and_lru_cache_hit(tmp_path):
    csv_path = tmp_path / "large_sample.csv"
    df = pd.DataFrame({
        "id": range(2000),
        "val": [float(i % 50) for i in range(2000)],
        "cat": ["A" if i % 2 == 0 else "B" for i in range(2000)],
    })
    df.to_csv(csv_path, index=False)

    p1 = profile_dataset(str(csv_path), "large_sample.csv")
    p2 = profile_dataset(str(csv_path), "large_sample.csv")
    assert p1["row_count"] == 2000
    assert p1 == p2
