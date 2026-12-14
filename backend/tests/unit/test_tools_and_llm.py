import io
import json
from unittest.mock import patch, MagicMock, AsyncMock
import pandas as pd
import pytest

from app.tools.quality import analyze_quality, apply_cleaning
from app.tools.combination import execute_join
from app.tools.statistics import calculate_descriptive_stats, calculate_correlations
from app.tools import llm_client


def test_quality_boolean_and_all_nan_safety():
    df = pd.DataFrame({
        "num": [10.0, 12.0, 11.0, 13.0, 1000.0, 12.0, 11.0, 10.0, 12.0, 11.0, 12.0, None],
        "flag": [True, False, True, True, False, True, False, True, False, True, False, True],
        "all_null": [None] * 12,
    })
    report = analyze_quality(df)
    assert report["issues"]["total_missing"] == 13
    assert "num" in report["issues"]["outliers"]
    assert "flag" not in report["issues"]["outliers"]

    cleaned = apply_cleaning(
        df,
        {
            "duplicates": "remove",
            "missing": {"num": "median", "all_null": "mean"},
            "outliers": {"num": "cap", "flag": "cap"},
        },
    )
    assert cleaned["num"].isna().sum() == 0
    assert cleaned["num"].max() < 1000.0
    assert cleaned["all_null"].isna().all()


def test_combination_nan_join_keys_do_not_match(tmp_path):
    left_csv = tmp_path / "left.csv"
    right_csv = tmp_path / "right.csv"
    pd.DataFrame({"id": [1, 2, None], "lval": ["a", "b", "c"]}).to_csv(left_csv, index=False)
    pd.DataFrame({"id": ["1", "2", None], "rval": ["x", "y", "z"]}).to_csv(right_csv, index=False)

    res = execute_join(
        {"left": "left.csv", "right": "right.csv", "left_key": "id", "right_key": "id", "type": "INNER"},
        {"left.csv": str(left_csv), "right.csv": str(right_csv)},
        output_dir=str(tmp_path),
    )
    out_df = pd.read_csv(res["result_path"])
    assert len(out_df) == 2
    assert set(out_df["lval"]) == {"a", "b"}


def test_statistics_exact_calculations():
    df = pd.DataFrame({"x": [2.0, 4.0, 6.0, 8.0], "y": [4.0, 8.0, 12.0, 16.0]})
    desc = calculate_descriptive_stats(df, ["x"])
    assert len(desc) == 1
    assert desc[0]["mean"] == 5.0
    assert desc[0]["median"] == 5.0
    assert desc[0]["min"] == 2.0
    assert desc[0]["max"] == 8.0

    corr = calculate_correlations(df, ["x", "y"])
    assert len(corr["strongest_positive"]) == 1
    assert corr["strongest_positive"][0]["correlation"] == pytest.approx(1.0, abs=1e-6)


@pytest.mark.anyio
async def test_llm_async_gemini_3_model_fallback_chain(monkeypatch):
    monkeypatch.setattr(llm_client.settings, "MISTRAL_API_KEY", "")
    monkeypatch.setattr(llm_client.settings, "GROQ_API_KEY", "")
    monkeypatch.setattr(llm_client.settings, "GROK_API_KEY", "")
    monkeypatch.setattr(llm_client.settings, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(
        llm_client.settings,
        "GEMINI_MODELS",
        "gemini-3.8-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite",
    )

    called_models = []

    async def fake_post(url, headers=None, json=None):
        called_models.append(json["model"])
        resp = MagicMock()
        if json["model"] in ("gemini-3.8-flash", "gemini-3.5-flash-lite"):
            resp.raise_for_status.side_effect = RuntimeError("rate limited")
            return resp
        resp.raise_for_status.return_value = None
        resp.json.return_value = {"choices": [{"message": {"content": '{"ok": true}'}}]}
        return resp

    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    mock_client.post = AsyncMock(side_effect=fake_post)

    with patch("app.tools.llm_client.httpx.AsyncClient", return_value=mock_client):
        out = await llm_client.call_llm_async([{"role": "user", "content": "hi"}])

    assert out == '{"ok": true}'
    assert called_models == ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
