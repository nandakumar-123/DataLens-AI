from fastapi.testclient import TestClient
import os
import uuid

from app.main import app

client = TestClient(app)

def test_upload_valid_csv(tmp_path):
    # Create a temporary CSV file
    csv_file = tmp_path / "test_data.csv"
    csv_file.write_text("id,name,value\n1,Test,100\n2,Data,200")
    
    with open(csv_file, "rb") as f:
        response = client.post(
            "/api/datasets/upload",
            files={"files": ("test_data.csv", f, "text/csv")}
        )
        
    assert response.status_code == 200
    data = response.json()
    assert "session_id" in data
    assert data["status"] == "created"
    assert len(data["datasets"]) == 1
    assert data["datasets"][0]["original_filename"] == "test_data.csv"
    assert data["datasets"][0]["mime_type"] == "text/csv"
    assert data["datasets"][0]["file_size_bytes"] > 0

def test_upload_multiple_files(tmp_path):
    # Create temporary files
    csv_file = tmp_path / "test1.csv"
    csv_file.write_text("col1,col2\n1,2")
    
    # Create a valid minimal XLSX workbook
    import pandas as pd
    xlsx_file = tmp_path / "test2.xlsx"
    pd.DataFrame({"col1": [1], "col2": [2]}).to_excel(xlsx_file, index=False)
    
    with open(csv_file, "rb") as f1, open(xlsx_file, "rb") as f2:
        response = client.post(
            "/api/datasets/upload",
            files=[
                ("files", ("test1.csv", f1, "text/csv")),
                ("files", ("test2.xlsx", f2, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
            ]
        )
        
    assert response.status_code == 200
    data = response.json()
    assert len(data["datasets"]) == 2
    filenames = [d["original_filename"] for d in data["datasets"]]
    assert "test1.csv" in filenames
    assert "test2.xlsx" in filenames

def test_upload_unsupported_file(tmp_path):
    zip_file = tmp_path / "archive.zip"
    zip_file.write_bytes(b"PK\x03\x04dummy zip")

    with open(zip_file, "rb") as f:
        response = client.post(
            "/api/datasets/upload",
            files={"files": ("archive.zip", f, "application/zip")}
        )

    assert response.status_code == 400
    assert "Unsupported format" in response.json()["detail"]

def test_upload_empty_file(tmp_path):
    empty_file = tmp_path / "empty.csv"
    empty_file.write_text("")
    
    with open(empty_file, "rb") as f:
        response = client.post(
            "/api/datasets/upload",
            files={"files": ("empty.csv", f, "text/csv")}
        )
        
    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()
