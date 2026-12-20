import json
import os
import sys
import numpy as np
import pandas as pd
import polars as pl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.database.database import Base, get_db
from app.main import app
from app.models.dataset import AnalysisSession
from app.tools.data_loader import load_dataframe


def test_csv_loading_and_dtype_preservation(tmp_path):
    csv_path = tmp_path / "sample.csv"
    df_in = pd.DataFrame({
        "id": [1, 2, 3, 4],
        "score": [1.5, 2.5, 3.5, 4.5],
        "label": ["a", "b", "a", "b"],
    })
    df_in.to_csv(csv_path, index=False)

    df_out = load_dataframe(str(csv_path))
    assert list(df_out.columns) == ["id", "score", "label"]
    assert len(df_out) == 4
    assert pd.api.types.is_integer_dtype(df_out["id"])
    assert pd.api.types.is_float_dtype(df_out["score"])

    df_sub = load_dataframe(str(csv_path), usecols=["id", "label"], nrows=2)
    assert list(df_sub.columns) == ["id", "label"]
    assert len(df_sub) == 2


def test_parquet_loading_via_installed_polars_engine(tmp_path):
    pq_path = tmp_path / "sample.parquet"
    pl_df = pl.DataFrame({
        "id": [10, 20, 30],
        "amount": [10.25, 20.5, 30.75],
        "region": ["North", "South", "East"],
    })
    pl_df.write_parquet(str(pq_path))

    df_out = load_dataframe(str(pq_path))
    assert list(df_out.columns) == ["id", "amount", "region"]
    assert len(df_out) == 3
    assert df_out["region"].tolist() == ["North", "South", "East"]

    df_sub = load_dataframe(str(pq_path), usecols=["id", "region"], nrows=2)
    assert list(df_sub.columns) == ["id", "region"]
    assert len(df_sub) == 2


def test_missing_empty_corrupted_and_unsupported_files(tmp_path):
    # 1. Missing file
    with pytest.raises(FileNotFoundError):
        load_dataframe(str(tmp_path / "does_not_exist.csv"))

    # 2. Empty 0-byte file
    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_bytes(b"")
    with pytest.raises(ValueError, match="empty"):
        load_dataframe(str(empty_csv))

    # 3. Corrupted parquet file
    bad_pq = tmp_path / "corrupt.parquet"
    bad_pq.write_bytes(b"NOT_A_VALID_PARQUET_HEADER")
    with pytest.raises(ValueError, match="Parquet"):
        load_dataframe(str(bad_pq))

    # 4. Unsupported extension
    bad_ext = tmp_path / "data.json"
    bad_ext.write_text('{"a": 1}', encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported"):
        load_dataframe(str(bad_ext))


def test_agent_compatibility_with_shared_loader(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "loader_test.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    try:
        pq_path = tmp_path / "agent4_data.parquet"
        pl.DataFrame({
            "age": [22, 28, 35, 41, 30, 26, 38, 45, 29, 33, 27, 40],
            "salary": [40000.0, 52000.0, 68000.0, 82000.0, 58000.0, 48000.0, 74000.0, 90000.0, 54000.0, 62000.0, 50000.0, 78000.0],
            "dept": ["Eng", "Eng", "Sales", "Sales", "Eng", "HR", "Sales", "Eng", "HR", "Sales", "HR", "Eng"],
        }).write_parquet(str(pq_path))

        db = TestingSessionLocal()
        try:
            db.add(AnalysisSession(
                id="sess-pq-compat",
                status="agent_3_completed",
                combined_dataset_path=str(pq_path),
            ))
            db.commit()
        finally:
            db.close()

        res = client.post("/api/analysis/sess-pq-compat/agent-4/analyze")
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["numerical_count"] == 2
        assert body["categorical_count"] == 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
