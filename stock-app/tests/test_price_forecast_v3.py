"""V3 tests: exact numeric Ridge parity, leakage, failure isolation, and API."""
from __future__ import annotations
import json
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from app.price_forecast import PRICE_FEATURES, PriceForecastModel, build_price_features
from app.features import filter_completed_bars
from app.errors import InsufficientDataError
from app.main import create_app
from tests.test_api_ui import FakeHistoryFetcher, FakeNewsFetcher, _build_recent_frame

def test_v3_exact_frozen_scaler_and_linear_estimator():
    from sklearn.preprocessing import StandardScaler
    from sklearn.linear_model import Ridge
    frame, last_date = _build_recent_frame(350)
    model = PriceForecastModel()
    completed, _, _ = filter_completed_bars(frame)
    f = build_price_features(completed, "US").tail(1)
    scaler = StandardScaler()
    scaler.mean_, scaler.scale_ = model.mean, model.scale
    scaler.var_ = model.scale ** 2
    scaler.n_features_in_ = len(PRICE_FEATURES)
    ridge = Ridge(alpha=1000)
    ridge.coef_, ridge.intercept_ = model.coef, model.intercept
    ridge.n_features_in_ = len(PRICE_FEATURES)
    vals = f[list(PRICE_FEATURES)].to_numpy()
    expected = float(ridge.predict(scaler.transform(vals))[0])
    result = model.predict(frame, "AAPL")
    assert result["latest_data_date"] == last_date
    assert result["candidate_return_pct"] == pytest.approx(expected*100)
    assert result["candidate_next_close"] == pytest.approx(f.close.iloc[-1]*(1+expected))
    assert result["reference_next_close"] == f.close.iloc[-1]
    assert result["candidate_range"][0] < result["candidate_next_close"] < result["candidate_range"][1]
    assert result["prospective_gate"] is False
    assert result["news_numeric_effect"] is None
    assert sum(x["bps"] for x in result["contributions_bps"]) + result["intercept_bps"] == pytest.approx(result["candidate_return_pct"]*100)

def test_v3_never_scores_short_or_missing_data_and_today_excluded():
    model = PriceForecastModel()
    short, _ = _build_recent_frame(30)
    with pytest.raises(InsufficientDataError):
        model.predict(short, "AAPL")
    long, _ = _build_recent_frame(350)
    result = model.predict(long, "AAPL")
    long.iloc[-1, long.columns.get_loc("Close")] = 100000
    assert model.predict(long, "AAPL") == result
    long.iloc[-2, long.columns.get_loc("Close")] = np.nan
    with pytest.raises(InsufficientDataError):
        model.predict(long, "AAPL")

def test_v3_market_and_chart_isolation():
    good, last = _build_recent_frame(350, tz="Asia/Kolkata", include_today=False)
    bad = good.copy()
    bad.iloc[-1, bad.columns.get_loc("Close")] = float("nan")
    client = TestClient(create_app(fetcher=FakeHistoryFetcher({"INFY.NS":good,"TCS.BO":bad}),news_fetcher=FakeNewsFetcher()))
    result = client.get("/api/price-forecast?symbol=INFY.NS").json()
    assert result["forecast"]["model"] == "StockLab V3 Ridge"
    assert result["forecast"]["currency"] == "INR"
    assert result["forecast"]["latest_data_date"] == last
    assert result["news"] is not None
    failure = client.get("/api/price-forecast?symbol=TCS.BO").json()
    assert failure["forecast"] is None
    assert failure["forecast_error"]["code"] == "insufficient_data"
    chart = client.get("/api/chart?symbol=TCS.BO")
    assert chart.status_code == 200
    assert chart.json()["chart"]["bars_count"] > 2
    assert chart.json()["latest_data_date"] != last
    assert "No missing values were filled" in chart.json()["data_quality_note"]
    assert client.get("/api/price-forecast?symbol=XAGUSD").status_code == 422
    health = client.get("/health").json()
    assert health["active_model"] == "StockLab V3 Ridge" and health["price_model_loaded"]
    assert client.get("/api/price-model").json()["provenance"]["test_candidate_interval_coverage"] == .8037
    assert "V3 · Next-session price research" in client.get("/model").text

def test_public_notebook_contains_no_execution_or_auth_metadata():
    from pathlib import Path
    nb = json.loads((Path(__file__).resolve().parents[1]/"stocklab-price-v3.ipynb").read_text())
    assert len(nb["cells"]) == 3
    assert all(c["execution_count"] is None and c["outputs"] == [] for c in nb["cells"] if c["cell_type"]=="code")
    assert "price_features" in "".join(nb["cells"][1]["source"])


def test_valid_input_matches_the_actual_kaggle_feature_function():
    import ast
    from pathlib import Path
    nb = json.loads((Path(__file__).resolve().parents[1]/"stocklab-price-v3.ipynb").read_text())
    source = "".join(nb["cells"][1]["source"])
    parsed = ast.parse(source)
    definition = next(n for n in parsed.body if isinstance(n, ast.FunctionDef) and n.name=="price_features")
    env={"pd":pd, "np":np}
    exec(compile(ast.Module(body=[definition], type_ignores=[]), "<kaggle feature function>", "exec"),env)
    data,_ = _build_recent_frame(350, include_today=False)
    exact = env["price_features"](data,"US")[list(PRICE_FEATURES)].to_numpy()
    active = build_price_features(data,"US")[list(PRICE_FEATURES)].to_numpy()
    np.testing.assert_allclose(exact,active,rtol=1e-10,atol=1e-12,equal_nan=True)
