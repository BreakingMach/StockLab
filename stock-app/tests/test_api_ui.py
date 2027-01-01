"""FastAPI endpoint, SSR UI, accessibility, disclaimer, and error-handling tests."""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.config import FEATURE_COLUMNS
from app.errors import DataProviderError, SymbolNotFoundError
from app.main import create_app
from app.news import NewsFetchError, build_gdelt_doc_url


class FakeHistoryFetcher:
    """Deterministic in-memory market data stub for HTTP/UI tests."""

    def __init__(self, frames: dict[str, pd.DataFrame]) -> None:
        self.frames = frames

    def fetch_daily_history(self, symbol: str, *, period: str = "6mo") -> pd.DataFrame:
        if symbol == "ERR502":
            raise DataProviderError("Simulated upstream failure", detail="502 test")
        if symbol not in self.frames:
            raise SymbolNotFoundError(f"No data for {symbol}")
        return self.frames[symbol]


class FakeNewsFetcher:
    """Deterministic in-memory GDELT-shaped JSON stub for HTTP/UI tests."""

    def fetch_news_payload(self, symbol: str) -> tuple[str, bytes]:
        import json

        if symbol == "CLOSEONLY":
            raise NewsFetchError("rate_limited", "Simulated HTTP 429 rate limit")
        pub = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        raw = json.dumps(
            {
                "articles": [
                    {
                        "title": f"{symbol} posts strong profit growth in quarterly update",
                        "url": "https://www.reuters.com/news/sample-1.html",
                        "seendate": pub,
                        "domain": "reuters.com",
                    },
                    {
                        "title": "Market waits for central bank remarks",
                        "url": "javascript:alert(1)",
                        "seendate": pub,
                        "domain": "example.com",
                    },
                ]
            }
        ).encode("utf-8")
        return build_gdelt_doc_url(symbol), raw


def _build_recent_frame(
    n_completed: int,
    *,
    tz: str = "America/New_York",
    include_today: bool = True,
    days_ago_offset: int = 1,
    include_ohlc: bool = True,
) -> tuple[pd.DataFrame, str]:
    now_local = pd.Timestamp.now(tz=tz).normalize()
    last_completed = now_local - pd.Timedelta(days=days_ago_offset)
    dates = pd.bdate_range(end=last_completed, periods=n_completed, tz=tz)
    closes = [150.0 + i * 0.5 + ((i % 4) - 1.5) * 0.9 for i in range(len(dates))]
    if include_ohlc:
        opens = [c * (1.0 + (0.004 if idx % 2 else -0.005)) for idx, c in enumerate(closes)]
        highs = [max(o, c) * 1.007 for o, c in zip(opens, closes)]
        lows = [min(o, c) * 0.993 for o, c in zip(opens, closes)]
        vols = [20_000_000.0 + idx * 100_000.0 for idx in range(len(closes))]
        df = pd.DataFrame(
            {"Open": opens, "High": highs, "Low": lows, "Close": closes, "Volume": vols},
            index=dates,
        )
    else:
        df = pd.DataFrame({"Close": closes}, index=dates)
    expected_latest_date = dates[-1].date().isoformat()
    if include_today:
        today_data = (
            {
                "Open": [9990.0],
                "High": [9999.0],
                "Low": [9980.0],
                "Close": [9999.0],
                "Volume": [1_000_000.0],
            }
            if include_ohlc
            else {"Close": [9999.0]}
        )
        today_bar = pd.DataFrame(today_data, index=pd.DatetimeIndex([now_local]))
        df = pd.concat([df, today_bar])
    return df, expected_latest_date


def _make_test_client() -> tuple[TestClient, str]:
    aapl_df, aapl_latest = _build_recent_frame(45, include_today=True, include_ohlc=True)
    msft_df, _ = _build_recent_frame(45, include_today=False, include_ohlc=True)
    closeonly_df, _ = _build_recent_frame(30, include_today=False, include_ohlc=False)
    short_df, _ = _build_recent_frame(12, include_today=False)
    stale_df, _ = _build_recent_frame(30, include_today=False, days_ago_offset=20)
    frames = {
        "AAPL": aapl_df,
        "MSFT": msft_df,
        "CLOSEONLY": closeonly_df,
        "SHORTCO": short_df,
        "STALECO": stale_df,
        "EMPTYCO": pd.DataFrame(),
    }
    app = create_app(fetcher=FakeHistoryFetcher(frames), news_fetcher=FakeNewsFetcher())
    return TestClient(app), aapl_latest


def test_health_and_provenance_endpoints() -> None:
    client, _ = _make_test_client()

    health = client.get("/health")
    assert health.status_code == 200
    h_body = health.json()
    assert h_body["status"] == "ok"
    assert h_body["model_loaded"] is True
    assert h_body["active_model"] == "StockLab V3 Ridge"
    assert h_body["model_file"] == "price_v3.json"
    assert h_body["legacy_features_in_order"] == list(FEATURE_COLUMNS)

    prov = client.get("/api/provenance")
    assert prov.status_code == 200
    p_body = prov.json()
    assert p_body["refit_through"] == "2026-12-23"
    assert p_body["train_symbols"] == ["MSFT", "JPM", "INFY.NS", "HINDCOPPER.NS"]


def test_index_renders_disclaimers_accessibility_and_static_assets() -> None:
    client, _ = _make_test_client()

    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.text
    assert 'lang="en"' in html
    assert 'for="symbol-input"' in html
    assert 'aria-describedby="symbol-hint"' in html
    assert "Experimental Research Only" not in html
    assert 'id="research-link"' in html
    audit = client.get("/model").text
    assert "Uncalibrated" in audit
    assert "Experimental" in audit
    assert "Not Trading Advice" in audit
    assert "50.0% vs 51.38%" in audit
    assert "51.35%" in audit
    assert "49.8% vs 51.68%" in audit
    assert "XAGUSD" in audit
    assert 'href="/static/styles.css?v=4.3.0"' in html
    assert 'src="/static/app.js?v=4.3.0"' in html
    assert "http://testserver/static/" not in html

    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert "--bg-page" in css.text

    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "/api/predict" in js.text


def test_api_predict_success_and_cohort_labels() -> None:
    client, expected_aapl_date = _make_test_client()

    res_aapl = client.post("/api/predict", json={"symbol": " aapl "})
    assert res_aapl.status_code == 200
    data = res_aapl.json()
    assert data["symbol"] == "AAPL"
    assert data["latest_data_date"] == expected_aapl_date
    assert data["excluded_today_bars"] == 1
    assert data["completed_bars_used"] == 45
    assert data["is_training_symbol"] is False
    assert data["feature_order"] == list(FEATURE_COLUMNS)
    assert [f["name"] for f in data["features"]] == list(FEATURE_COLUMNS)
    assert 0.0 < data["up_score"] < 1.0
    assert data["up_score"] + data["down_or_flat_score"] == pytest.approx(1.0, abs=1e-6)
    assert "uncalibrated" in data["score_disclaimer"].lower()
    assert "50.0% vs 51.38%" in data["generalization_warning"]
    assert "51.35%" in data["generalization_warning"]
    assert data["chart"]["bars_count"] == 45
    assert data["chart"]["mode"] == "candlestick"
    assert data["news"]["status"] == "ok"
    assert data["news"]["positive_count"] == 1
    assert data["news"]["items"][1]["url"] is None

    res_closeonly = client.post("/api/predict", json={"symbol": "CLOSEONLY"})
    assert res_closeonly.status_code == 200
    assert res_closeonly.json()["chart"]["mode"] == "close_only"
    assert res_closeonly.json()["news"]["status"] == "rate_limited"

    res_msft = client.post("/api/predict", json={"symbol": "MSFT"})
    assert res_msft.status_code == 200
    assert res_msft.json()["is_training_symbol"] is True


def test_ssr_post_form_and_query_string_and_xss_escaping() -> None:
    client, _ = _make_test_client()

    res_post = client.post("/", data={"symbol": "MSFT"})
    assert res_post.status_code == 200
    assert "MSFT" in res_post.text
    assert "Forecast unavailable" in res_post.text  # This fixture has fewer than 253 bars.
    assert "V3 · MSFT" in res_post.text
    assert "Not Trading Advice" not in res_post.text
    assert "Symbol News &amp; Headline Sentiment" in res_post.text
    assert "Headline sentiment is separate" in res_post.text
    assert "XGBoost" not in res_post.text
    assert "<svg" in res_post.text

    res_xag = client.get("/?symbol=XAGUSD")
    assert res_xag.status_code == 422
    assert "XAGUSD spot was unavailable from the tested Yahoo endpoint" in res_xag.text

    res_xss = client.post("/", data={"symbol": "<script>alert(1)</script>"})
    assert res_xss.status_code == 400
    assert "<script>alert(1)</script>" not in res_xss.text
    assert "<SCRIPT>ALERT(1)</SCRIPT>" not in res_xss.text
    assert "&lt;SCRIPT&gt;ALERT(1)&lt;/SCRIPT&gt;" in res_xss.text


@pytest.mark.parametrize(
    ("symbol", "expected_status", "expected_code"),
    [
        ("", 400, "invalid_symbol"),
        ("AAPL$", 400, "invalid_symbol"),
        ("XAGUSD", 422, "unsupported_instrument"),
        ("SI=F", 422, "unsupported_instrument"),
        ("^GSPC", 422, "unsupported_instrument"),
        ("MISSING", 404, "symbol_not_found"),
        ("EMPTYCO", 422, "insufficient_data"),
        ("SHORTCO", 422, "insufficient_data"),
        ("STALECO", 422, "stale_data"),
        ("ERR502", 502, "data_provider_error"),
    ],
)
def test_api_predict_error_responses(
    symbol: str, expected_status: int, expected_code: str
) -> None:
    client, _ = _make_test_client()
    resp = client.post("/api/predict", json={"symbol": symbol})
    assert resp.status_code == expected_status
    body = resp.json()
    assert body["error"]["code"] == expected_code
    assert body["error"]["message"]


def test_create_app_with_missing_model_and_chart_edge_cases(tmp_path) -> None:
    from app.chart import build_sparkline_geometry
    from app.config import Settings
    from app.errors import ModelLoadError
    from app.features import PricePoint

    bad_settings = Settings(
        model_path=tmp_path / "missing_model.json",
        max_staleness_days=10,
        history_period="6mo",
    )
    with pytest.raises(ModelLoadError):
        create_app(settings=bad_settings)

    assert build_sparkline_geometry(()) is None
    assert build_sparkline_geometry((PricePoint("2026-12-23", 100.0),)) is None
    flat_chart = build_sparkline_geometry(
        (PricePoint("2026-12-22", 100.0), PricePoint("2026-12-23", 100.0))
    )
    assert flat_chart is not None
    assert flat_chart["window_change_formatted"] == "0.00%"


def test_api_predict_returns_503_when_yfinance_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import builtins
    import sys

    real_import = builtins.__import__

    def fake_import(name: str, *args, **kwargs):
        if name == "yfinance":
            raise ImportError("No module named 'yfinance'")
        return real_import(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "yfinance", raising=False)
    monkeypatch.setattr(builtins, "__import__", fake_import)

    app = create_app()
    client = TestClient(app)
    resp = client.post("/api/predict", json={"symbol": "AAPL"})
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "data_provider_unavailable"


def test_render_config_paths_and_dependency_constraints() -> None:
    from pathlib import Path
    import yaml
    from app.config import DEFAULT_MODEL_PATH
    from app.main import STATIC_DIR, TEMPLATES_DIR

    app_root = Path(__file__).resolve().parent.parent
    assert DEFAULT_MODEL_PATH.exists()
    assert STATIC_DIR.is_dir()
    assert TEMPLATES_DIR.is_dir()

    render_cfg = yaml.safe_load((app_root / "render.yaml").read_text(encoding="utf-8"))
    svc = render_cfg["services"][0]
    assert svc["runtime"] == "python"
    assert svc["buildCommand"] == "pip install -r requirements.txt"
    assert svc["startCommand"] == "uvicorn app.main:app --host 0.0.0.0 --port $PORT"
    assert "--proxy-headers" not in svc["startCommand"]
    assert "--forwarded-allow-ips" not in svc["startCommand"]
    assert svc["healthCheckPath"] == "/health"

    procfile = (app_root / "Procfile").read_text(encoding="utf-8").strip()
    assert procfile == f"web: {svc['startCommand']}"

    reqs = (app_root / "requirements.txt").read_text(encoding="utf-8")
    assert "xgboost==3.2.0" in reqs
    assert "yfinance==1.9.0" in reqs

def test_chart_without_prediction(monkeypatch):
    client, _ = _make_test_client()
    from app.service import PredictionService
    def fail(*args, **kwargs):
        raise AssertionError("Chart should not trigger analysis")
    monkeypatch.setattr(PredictionService, "predict", fail)
    response = client.get("/api/chart", params={"symbol":"MSFT"})
    assert response.status_code == 200
    assert response.json()["chart"]["bars"]
    assert client.get("/api/chart?symbol=XAGUSD").status_code == 422


def test_launch_health_cors_is_limited_to_public_readiness_route() -> None:
    client, _ = _make_test_client()
    health = client.get("/health", headers={"Origin": "https://breakingmach.github.io"})
    assert health.status_code == 200
    assert health.headers["access-control-allow-origin"] == "https://breakingmach.github.io"
    assert health.headers["cache-control"] == "no-store"
    assert health.json()["model_loaded"] is True
    other = client.get("/api/provenance", headers={"Origin": "https://breakingmach.github.io"})
    assert "access-control-allow-origin" not in other.headers
