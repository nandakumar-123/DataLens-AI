import io
from unittest.mock import patch, AsyncMock
import pandas as pd
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


@patch("app.api.routes.agent2.recommend_cleaning", new_callable=AsyncMock)
def test_dataset_versioning_undo_and_audit_logs(mock_rec):
    mock_rec.return_value = {
        "recommendations": {"missing": {"val": {"method": "median", "reason": "test"}}, "outliers": {}, "duplicates": {"method": "remove", "reason": "test"}},
        "ai_summary": "Needs cleaning.",
    }

    df = pd.DataFrame({
        "id": [1, 1, 2, 3],
        "val": [10.0, 10.0, None, 30.0],
    })
    buf = io.BytesIO(df.to_csv(index=False).encode("utf-8"))
    up = client.post("/api/datasets/upload", files=[("files", ("v.csv", buf, "text/csv"))])
    assert up.status_code == 200
    session_id = up.json()["session_id"]

    assert client.post(f"/api/analysis/{session_id}/agent-1/profile").status_code == 200
    assert client.post(f"/api/analysis/{session_id}/agent-2/analyze").status_code == 200

    c1 = client.post(
        f"/api/analysis/{session_id}/agent-2/clean",
        json={"duplicates": "remove", "missing": {"val": "median"}, "outliers": {}},
    )
    assert c1.status_code == 200

    versions = client.get(f"/api/analysis/{session_id}/agent-2/versions")
    assert versions.status_code == 200
    v_list = versions.json()
    assert len(v_list) >= 2
    assert v_list[-1]["operation"] == "cleaning_attempt_1"

    undo = client.post(f"/api/analysis/{session_id}/agent-2/undo")
    assert undo.status_code == 200
    assert undo.json()["attempts"] == 0

    logs = client.get(f"/api/analysis/{session_id}/audit-logs")
    assert logs.status_code == 200
    actions = [entry["action"] for entry in logs.json()]
    assert "single_dataset_bypass" in actions
    assert "clean_approved" in actions
    assert "undo_cleaning" in actions
