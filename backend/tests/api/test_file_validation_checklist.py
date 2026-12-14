import io
import json
import polars as pl
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.mcp.client_manager import call_mcp_tool

client = TestClient(app)


def test_validate_and_upload_json_parquet_and_txt(tmp_path):
    # 1. Valid JSON
    json_bytes = json.dumps([
        {"id": 1, "name": "Alice", "score": 95.5},
        {"id": 2, "name": "Bob", "score": 88.0},
    ]).encode("utf-8")
    v_json = client.post(
        "/api/datasets/validate",
        files=[("files", ("records.json", io.BytesIO(json_bytes), "application/json"))],
    )
    assert v_json.status_code == 200
    assert v_json.json()["can_proceed"] is True
    assert v_json.json()["files"][0]["summary"]["rows"] == 2

    up_json = client.post(
        "/api/datasets/upload",
        files=[("files", ("records.json", io.BytesIO(json_bytes), "application/json"))],
    )
    assert up_json.status_code == 200
    assert client.post(f"/api/analysis/{up_json.json()['session_id']}/agent-1/profile").status_code == 200

    # 2. Valid Parquet
    pq_path = tmp_path / "metrics.parquet"
    pl.DataFrame({"id": [1, 2, 3], "val": [10.0, 20.0, 30.0]}).write_parquet(pq_path)
    with open(pq_path, "rb") as f:
        pq_bytes = f.read()

    v_pq = client.post(
        "/api/datasets/validate",
        files=[("files", ("metrics.parquet", io.BytesIO(pq_bytes), "application/octet-stream"))],
    )
    assert v_pq.status_code == 200
    assert v_pq.json()["can_proceed"] is True
    assert v_pq.json()["files"][0]["summary"]["rows"] == 3

    up_pq = client.post(
        "/api/datasets/upload",
        files=[("files", ("metrics.parquet", io.BytesIO(pq_bytes), "application/octet-stream"))],
    )
    assert up_pq.status_code == 200
    assert client.post(f"/api/analysis/{up_pq.json()['session_id']}/agent-1/profile").status_code == 200

    # 3. Valid tab-delimited TXT
    txt_bytes = b"id\tcategory\tamount\n1\tbooks\t12.5\n2\tmusic\t19.0\n"
    v_txt = client.post(
        "/api/datasets/validate",
        files=[("files", ("sales.txt", io.BytesIO(txt_bytes), "text/plain"))],
    )
    assert v_txt.status_code == 200
    assert v_txt.json()["can_proceed"] is True
    assert v_txt.json()["files"][0]["summary"]["columns"] == 3

    up_txt = client.post(
        "/api/datasets/upload",
        files=[("files", ("sales.txt", io.BytesIO(txt_bytes), "text/plain"))],
    )
    assert up_txt.status_code == 200
    assert client.post(f"/api/analysis/{up_txt.json()['session_id']}/agent-1/profile").status_code == 200


def test_video_and_audio_media_warnings_block_upload():
    for fname, mime, expected_word in [
        ("lecture.mp4", "video/mp4", "video"),
        ("podcast.mp3", "audio/mpeg", "audio"),
    ]:
        v = client.post(
            "/api/datasets/validate",
            files=[("files", (fname, io.BytesIO(b"fake media stream bytes"), mime))],
        )
        assert v.status_code == 200
        body = v.json()
        assert body["can_proceed"] is False
        assert body["has_media_files"] is True
        assert any("media-processing" in w.lower() for w in body["media_warnings"])
        assert body["files"][0]["media_type"] == expected_word

        up = client.post(
            "/api/datasets/upload",
            files=[("files", (fname, io.BytesIO(b"fake media stream bytes"), mime))],
        )
        assert up.status_code == 400
        assert "media-processing" in up.json()["detail"].lower()


def test_corrupted_encrypted_and_executable_files_are_blocked():
    # Encrypted OLE2 XLSX
    enc_xlsx = client.post(
        "/api/datasets/validate",
        files=[("files", ("locked.xlsx", io.BytesIO(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1encrypted"), "application/octet-stream"))],
    )
    assert enc_xlsx.status_code == 200
    assert enc_xlsx.json()["can_proceed"] is False
    checks = {c["id"]: c for c in enc_xlsx.json()["files"][0]["checklist"]}
    assert checks["not_corrupted_or_encrypted"]["status"] == "fail"

    # Executable MZ disguised as CSV
    exe_csv = client.post(
        "/api/datasets/validate",
        files=[("files", ("payload.csv", io.BytesIO(b"MZ\x90\x00\x03\x00\x00\x00"), "text/csv"))],
    )
    assert exe_csv.status_code == 200
    assert exe_csv.json()["can_proceed"] is False
    checks = {c["id"]: c for c in exe_csv.json()["files"][0]["checklist"]}
    assert checks["safe_content"]["status"] == "fail"

    # Corrupted Parquet
    bad_pq = client.post(
        "/api/datasets/validate",
        files=[("files", ("broken.parquet", io.BytesIO(b"NOT_PARQUET_DATA"), "application/octet-stream"))],
    )
    assert bad_pq.json()["can_proceed"] is False

    # Corrupted JSON
    bad_json = client.post(
        "/api/datasets/validate",
        files=[("files", ("broken.json", io.BytesIO(b"{bad json"), "application/json"))],
    )
    assert bad_json.json()["can_proceed"] is False


def test_sensitive_pii_columns_trigger_warning_status():
    csv_bytes = b"user_id,email,password,ssn\n1,a@example.com,pw1,123-45-6789\n"
    res = client.post(
        "/api/datasets/validate",
        files=[("files", ("users.csv", io.BytesIO(csv_bytes), "text/csv"))],
    )
    assert res.status_code == 200
    rep = res.json()["files"][0]
    assert rep["can_proceed"] is True
    assert rep["overall_status"] == "warning"
    assert set(rep["summary"]["sensitive_columns"]) == {"email", "password", "ssn"}
    checks = {c["id"]: c for c in rep["checklist"]}
    assert checks["sensitive_data_check"]["status"] == "warn"


@pytest.mark.anyio
async def test_mcp_validate_dataset_file_tool(tmp_path):
    sample = tmp_path / "clean.csv"
    sample.write_text("col_a,col_b\n1,x\n2,y\n", encoding="utf-8")
    report = await call_mcp_tool("sqlite", "validate_dataset_file", {"file_path": str(sample)})
    assert report["can_proceed"] is True
    assert report["summary"]["rows"] == 2
    assert len(report["checklist"]) == 8
