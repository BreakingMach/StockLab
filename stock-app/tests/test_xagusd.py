"""Tests for Spot XAG/USD unavailability, configuration path, and non-substitution."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.xagusd import inspect_xagusd_status


def test_xagusd_defaults_to_configuration_required_without_fabricating_score(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in (
        "XAGUSD_PROVIDER",
        "TWELVEDATA_API_KEY",
        "ALPHAVANTAGE_API_KEY",
        "METALPRICEAPI_API_KEY",
        "CURRENCYFREAKS_API_KEY",
        "STOOQ_API_KEY",
        "XAGUSD_MODEL_PATH",
    ):
        monkeypatch.delenv(var, raising=False)

    status = inspect_xagusd_status()
    assert status.symbol == "XAG/USD"
    assert status.status == "configuration_required"
    assert status.score_available is False
    assert status.has_provider_key is False
    assert status.has_separate_silver_model is False
    assert "404" in status.reason
    assert "2015-01-02" in status.reason
    assert "0.062837" in status.reason
    assert "blended official-source / central-bank daily reference rate" in status.reason
    assert "personal and non-commercial projects" in status.reason
    assert "commercial use requires an API key plan" in status.reason
    assert "distinct from live or continuous market spot XAG/USD" in status.reason
    assert "SI=F" in status.non_substitution_policy
    assert "SLV" in status.non_substitution_policy
    assert "pooled_equity_model.json" in status.non_substitution_policy
    providers_by_id = {opt.id: opt for opt in status.provider_options}
    assert {
        "twelvedata",
        "alphavantage",
        "metalpriceapi",
        "currencyfreaks_keyed",
        "stooq",
    } <= set(providers_by_id)
    cf_notes = providers_by_id["currencyfreaks_keyed"].notes
    assert "blended official-source/central-bank" in cf_notes
    assert "personal and non-commercial projects" in cf_notes
    assert "commercial use requires a paid API key plan" in cf_notes


def test_xagusd_detects_key_without_running_equities_model_or_fabricating_score(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TWELVEDATA_API_KEY", "test_key_value")
    monkeypatch.delenv("XAGUSD_MODEL_PATH", raising=False)

    status = inspect_xagusd_status()
    assert status.configured_provider == "twelvedata"
    assert status.has_provider_key is True
    assert status.has_separate_silver_model is False
    assert status.score_available is False
    assert "equities model is never applied to silver" in status.reason.lower()


def test_xagusd_endpoint_ui_panel_and_predict_rejection() -> None:
    client = TestClient(create_app())

    resp = client.get("/api/xagusd/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "configuration_required"
    assert body["score_available"] is False

    home = client.get("/")
    assert home.status_code == 200
    assert "Spot XAG/USD Research" in home.text
    assert 'id="silver-price"' in home.text and "Historical data requirements" in home.text
    assert "TWELVEDATA_API_KEY" in home.text

    for sym in ("XAGUSD", "XAG/USD", "XAGUSD=X"):
        err = client.post("/api/predict", json={"symbol": sym})
        assert err.status_code == 422
        assert err.json()["error"]["code"] == "unsupported_instrument"
