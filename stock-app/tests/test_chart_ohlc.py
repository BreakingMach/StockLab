"""Synthetic mocked OHLCV tests: dates, adjustments, invalid/missing OHLC, and no-lookahead."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.chart import build_terminal_chart_payload
from app.features import prepare_latest_inference_row
from app.main import create_app


def _make_synthetic_ohlcv(
    n_completed: int = 40,
    *,
    tz: str = "America/New_York",
    end_date: str = "2026-12-23",
    include_volume: bool = True,
) -> pd.DataFrame:
    dates = pd.bdate_range(end=end_date, periods=n_completed, tz=tz)
    rng = np.random.default_rng(123)
    closes = [180.0]
    for _ in range(n_completed - 1):
        closes.append(closes[-1] * (1.0 + float(rng.normal(0.001, 0.014))))

    opens: list[float] = []
    highs: list[float] = []
    lows: list[float] = []
    vols: list[float] = []
    for idx, c in enumerate(closes):
        o = c * (1.0 + (0.006 if idx % 2 else -0.007))
        h = max(o, c) * 1.008
        low_v = min(o, c) * 0.992
        opens.append(round(o, 4))
        highs.append(round(h, 4))
        lows.append(round(low_v, 4))
        vols.append(float(25_000_000 + idx * 300_000))

    data: dict[str, object] = {
        "Open": opens,
        "High": highs,
        "Low": lows,
        "Close": [round(c, 4) for c in closes],
    }
    if include_volume:
        data["Volume"] = vols
    return pd.DataFrame(data, index=dates)


def test_candlestick_payload_dates_labels_and_overlays() -> None:
    df = _make_synthetic_ohlcv(40)
    as_of = pd.Timestamp("2026-12-24 10:15:00", tz="America/New_York")
    feat_res = prepare_latest_inference_row(df, symbol="AAPL", as_of=as_of)

    assert feat_res.ohlc_available is True
    assert feat_res.has_volume is True
    assert feat_res.skipped_ohlc_bars == 0
    assert len(feat_res.ohlc_bars) == 40
    assert feat_res.ohlc_bars[-1].date == "2026-12-23"
    assert feat_res.ohlc_bars[0].ma_5 is None
    assert feat_res.ohlc_bars[4].ma_5 is not None
    assert feat_res.ohlc_bars[18].ma_20 is None
    assert feat_res.ohlc_bars[19].ma_20 is not None

    chart = build_terminal_chart_payload(
        symbol="AAPL",
        latest_date=feat_res.latest_date,
        recent_series=feat_res.recent_series,
        ohlc_bars=feat_res.ohlc_bars,
        ohlc_available=feat_res.ohlc_available,
        skipped_ohlc_bars=feat_res.skipped_ohlc_bars,
        has_volume=feat_res.has_volume,
    )
    assert chart is not None
    assert chart["mode"] == "candlestick"
    assert chart["source"] == "Yahoo Finance (yfinance)"
    assert chart["symbol"] == "AAPL"
    assert "auto_adjust=True" in chart["adjustment"]
    assert "1D" in chart["interval"]
    assert chart["latest_completed_bar"] == "2026-12-23"
    assert "not a forecast" in chart["historical_notice"].lower()
    assert chart["ssr_svg"] is not None
    assert len(chart["ssr_svg"]["candles"]) == 40
    assert chart["summary"]["up_sessions"] + chart["summary"]["down_or_flat_sessions"] == 40


def test_split_and_dividend_adjusted_ohlc_preserves_continuous_returns() -> None:
    # Build unadjusted OHLC across a 2:1 split at bar 25, then apply auto_adjust=True scaling
    # matching yfinance's dividend & split adjusted output.
    dates = pd.bdate_range(end="2026-12-23", periods=35, tz="America/New_York")
    raw_closes = [200.0 + i * 1.0 for i in range(35)]
    adj_factor = 0.5  # prior bars halved after 2:1 split at index 25
    adj_closes = [c * adj_factor for c in raw_closes]

    adjusted_df = pd.DataFrame(
        {
            "Open": [c * 0.995 for c in adj_closes],
            "High": [c * 1.005 for c in adj_closes],
            "Low": [c * 0.990 for c in adj_closes],
            "Close": adj_closes,
            "Volume": [10_000_000] * 35,
        },
        index=dates,
    )

    unadjusted_split_df = adjusted_df.copy()
    for col in ("Open", "High", "Low", "Close"):
        unadjusted_split_df.iloc[:25, unadjusted_split_df.columns.get_loc(col)] *= 2.0

    as_of = pd.Timestamp("2026-12-24", tz="America/New_York")
    adj_res = prepare_latest_inference_row(adjusted_df, symbol="SPLIT", as_of=as_of)
    unadj_res = prepare_latest_inference_row(unadjusted_split_df, symbol="SPLIT", as_of=as_of)

    # Adjusted series reflects smooth ~0.4% daily return rather than artificial -50% split drop.
    assert abs(adj_res.feature_values["return_20"]) < 0.15
    assert unadj_res.feature_values["return_20"] < -0.4
    assert adj_res.ohlc_bars[0].close == pytest.approx(100.0, abs=1e-6)
    assert adj_res.ohlc_bars[-1].close == pytest.approx(117.0, abs=1e-6)


def test_invalid_and_missing_ohlc_falls_back_honestly() -> None:
    df = _make_synthetic_ohlcv(30, include_volume=False)
    as_of = pd.Timestamp("2026-12-24", tz="America/New_York")

    # Missing Volume -> has_volume False (candlesticks still valid).
    no_vol = prepare_latest_inference_row(df, symbol="NOVOL", as_of=as_of)
    assert no_vol.ohlc_available is True
    assert no_vol.has_volume is False

    # Close-only DataFrame -> close_only mode, never fabricates OHLC candles.
    close_only_df = df[["Close"]].copy()
    close_only = prepare_latest_inference_row(close_only_df, symbol="CLOSEONLY", as_of=as_of)
    assert close_only.ohlc_available is False
    assert close_only.ohlc_bars == ()
    close_chart = build_terminal_chart_payload(
        symbol="CLOSEONLY",
        latest_date=close_only.latest_date,
        recent_series=close_only.recent_series,
        ohlc_bars=close_only.ohlc_bars,
        ohlc_available=close_only.ohlc_available,
        skipped_ohlc_bars=close_only.skipped_ohlc_bars,
        has_volume=close_only.has_volume,
    )
    assert close_chart is not None
    assert close_chart["mode"] == "close_only"
    assert "unavailable" in close_chart["ohlc_status_note"].lower()

    # Corrupt historical OHLC rows (NaN Open, High < Low, negative Low) are skipped cleanly.
    corrupt_df = _make_synthetic_ohlcv(30, include_volume=True)
    corrupt_df.iloc[2, corrupt_df.columns.get_loc("Open")] = float("nan")
    corrupt_df.iloc[4, corrupt_df.columns.get_loc("High")] = 1.0
    corrupt_df.iloc[4, corrupt_df.columns.get_loc("Low")] = 500.0
    corrupt_df.iloc[6, corrupt_df.columns.get_loc("Low")] = -5.0
    corrupt_res = prepare_latest_inference_row(corrupt_df, symbol="PARTIAL", as_of=as_of)
    assert corrupt_res.ohlc_available is True
    assert corrupt_res.skipped_ohlc_bars == 3
    assert len(corrupt_res.ohlc_bars) == 27

    # When fewer than 2 valid OHLC bars remain, falls back to close_only rather than faking bars.
    mostly_missing = _make_synthetic_ohlcv(25)
    mostly_missing.iloc[:-1, mostly_missing.columns.get_loc("Open")] = float("nan")
    fallback_res = prepare_latest_inference_row(mostly_missing, symbol="BADOHLC", as_of=as_of)
    assert fallback_res.ohlc_available is False
    assert fallback_res.skipped_ohlc_bars == 24


def test_partial_and_future_ohlc_bars_excluded_from_chart_and_features() -> None:
    clean_df = _make_synthetic_ohlcv(35, end_date="2026-12-23")
    as_of = pd.Timestamp("2026-12-24 11:45:00", tz="America/New_York")

    partial_today = pd.DataFrame(
        {
            "Open": [1.0],
            "High": [99999.0],
            "Low": [0.5],
            "Close": [99999.0],
            "Volume": [999_999_999.0],
        },
        index=pd.DatetimeIndex([as_of]),
    )
    future_bar = pd.DataFrame(
        {
            "Open": [500.0],
            "High": [550.0],
            "Low": [490.0],
            "Close": [540.0],
            "Volume": [10_000_000.0],
        },
        index=pd.DatetimeIndex([pd.Timestamp("2026-12-28 00:00:00", tz="America/New_York")]),
    )
    dirty_df = pd.concat([clean_df, partial_today, future_bar])

    clean_res = prepare_latest_inference_row(clean_df, symbol="AAPL", as_of=as_of)
    dirty_res = prepare_latest_inference_row(dirty_df, symbol="AAPL", as_of=as_of)

    assert dirty_res.excluded_today_bars_count == 2
    assert dirty_res.latest_date == "2026-12-23"
    assert dirty_res.feature_values == clean_res.feature_values
    assert dirty_res.ohlc_bars == clean_res.ohlc_bars


def test_terminal_ui_empty_state_candlestick_svg_and_keyboard_elements() -> None:
    class StubFetcher:
        def __init__(self, frame: pd.DataFrame) -> None:
            self.frame = frame

        def fetch_daily_history(self, symbol: str, *, period: str = "6mo") -> pd.DataFrame:
            return self.frame

    class StubNewsFetcher:
        def fetch_news_payload(self, symbol: str) -> tuple[str, bytes]:
            return (
                "https://api.gdeltproject.org/api/v2/doc/doc?query=AAPL",
                b'{"articles": []}',
            )

    now_local = pd.Timestamp.now(tz="America/New_York").normalize()
    last_completed = (now_local - pd.Timedelta(days=1)).date().isoformat()
    ohlcv = _make_synthetic_ohlcv(40, end_date=last_completed)
    client = TestClient(create_app(fetcher=StubFetcher(ohlcv), news_fetcher=StubNewsFetcher()))

    empty_resp = client.get("/")
    assert empty_resp.status_code == 200
    assert "No ticker loaded yet" in empty_resp.text
    assert "No placeholder or synthetic market data is shown here" in empty_resp.text
    assert 'class="body-up"' not in empty_resp.text

    loaded = client.get("/?symbol=AAPL")
    assert loaded.status_code == 200
    html = loaded.text
    assert 'id="chart-viewport"' in html
    assert 'tabindex="0"' in html
    assert 'aria-roledescription="interactive historical daily candlestick chart"' in html
    assert 'class="body-up"' in html or 'class="body-down"' in html
    assert 'class="ma5-line"' in html
    assert 'class="ma20-line"' in html
    assert "Yahoo Finance (yfinance)" in html
    assert "auto_adjust=True" in html
    assert "ohlc-table-details" in html
