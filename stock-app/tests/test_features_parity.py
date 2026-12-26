"""Feature parity, target parity, boundary, and strict no-lookahead tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.config import FEATURE_COLUMNS
from app.errors import InsufficientDataError, StaleDataError
from app.features import (
    compute_pooled_features,
    compute_training_target,
    prepare_latest_inference_row,
)
from app.model import DirectionModel


def _make_price_frame(
    closes: list[float],
    *,
    start: str = "2026-10-01",
    tz: str | None = "America/New_York",
    freq: str = "B",
    extra_last_ts: pd.Timestamp | None = None,
    extra_last_close: float | None = None,
) -> pd.DataFrame:
    dates = pd.bdate_range(start=start, periods=len(closes), freq=freq, tz=tz)
    df = pd.DataFrame(
        {
            "Open": closes,
            "High": [c * 1.01 for c in closes],
            "Low": [c * 0.99 for c in closes],
            "Close": closes,
            "Volume": [1_000_000] * len(closes),
        },
        index=dates,
    )
    if extra_last_ts is not None and extra_last_close is not None:
        extra = pd.DataFrame(
            {
                "Open": [extra_last_close],
                "High": [extra_last_close * 1.01],
                "Low": [extra_last_close * 0.99],
                "Close": [extra_last_close],
                "Volume": [500_000],
            },
            index=pd.DatetimeIndex([extra_last_ts]),
        )
        df = pd.concat([df, extra])
    return df


def _notebook_reference_features_and_target(prices: pd.DataFrame) -> pd.DataFrame:
    """Exact copy of the pooled training cell logic from pooled-equity-research-draft.ipynb."""
    prices = prices[prices.index < pd.Timestamp.now(tz=prices.index.tz).normalize()]
    close = prices["Close"].astype(float)
    f = pd.DataFrame(index=close.index)
    f["return_1"] = close.pct_change(1, fill_method=None)
    f["return_5"] = close.pct_change(5, fill_method=None)
    f["return_20"] = close.pct_change(20, fill_method=None)
    f["close_vs_ma_5"] = close / close.rolling(5).mean() - 1
    f["close_vs_ma_20"] = close / close.rolling(20).mean() - 1
    f["volatility_20"] = f["return_1"].rolling(20).std()
    f["forward_return"] = close.shift(-1) / close - 1
    f["target"] = (f["forward_return"] > 0).astype(int)
    return f


def test_feature_order_and_numerical_parity_with_notebook_cell() -> None:
    rng = np.random.default_rng(42)
    returns = rng.normal(0.0005, 0.018, size=60)
    closes = [100.0]
    for r in returns:
        closes.append(closes[-1] * (1.0 + float(r)))
    # Include an exact 0% day to verify target strictness (> 0 vs == 0).
    closes[35] = closes[34]

    # End bars cleanly in the past relative to current date so reference cutoff keeps all rows.
    prices = _make_price_frame(closes, start="2025-01-02", tz="America/New_York")
    ref = _notebook_reference_features_and_target(prices)

    cols = list(FEATURE_COLUMNS)
    assert cols == [
        "return_1",
        "return_5",
        "return_20",
        "close_vs_ma_5",
        "close_vs_ma_20",
        "volatility_20",
    ]

    app_features = compute_pooled_features(prices["Close"])
    app_target = compute_training_target(prices["Close"])

    assert list(app_features.columns) == cols
    valid_mask = ref[cols].notna().all(axis=1)
    assert valid_mask.sum() == len(closes) - 20

    np.testing.assert_allclose(
        app_features.loc[valid_mask, cols].to_numpy(),
        ref.loc[valid_mask, cols].to_numpy(),
        rtol=0.0,
        atol=1e-12,
    )

    valid_tgt_mask = ref["forward_return"].notna()
    np.testing.assert_allclose(
        app_target.loc[valid_tgt_mask, "forward_return"].to_numpy(),
        ref.loc[valid_tgt_mask, "forward_return"].to_numpy(),
        rtol=0.0,
        atol=1e-12,
    )
    assert (app_target.loc[valid_tgt_mask, "target"] == ref.loc[valid_tgt_mask, "target"]).all()
    # Zero forward return at index 34 -> 35 must map to target 0.
    assert app_target["target"].iloc[34] == 0

    # End-to-end scoring parity on the latest bar.
    model_path = Path(__file__).resolve().parent.parent / "model" / "pooled_equity_model.json"
    model = DirectionModel.load_from_path(model_path)
    as_of = prices.index[-1] + pd.Timedelta(days=1)
    inf_res = prepare_latest_inference_row(
        prices, symbol="TEST", as_of=as_of, max_staleness_days=10
    )
    app_up, app_down = model.predict_up_down_scores(inf_res.feature_row)
    ref_proba = model._classifier.predict_proba(ref[cols].tail(1))[0]
    assert app_up == pytest.approx(float(ref_proba[1]), abs=1e-12)
    assert app_down == pytest.approx(float(ref_proba[0]), abs=1e-12)


@pytest.mark.parametrize("tz", ["UTC", "America/New_York", "Asia/Kolkata", None])
def test_no_lookahead_excludes_today_bar_and_perturbing_it_does_not_change_score(
    tz: str | None,
) -> None:
    closes = [100.0 + i * 0.4 + ((-1) ** i) * 0.8 for i in range(30)]
    base_prices = _make_price_frame(closes, start="2026-10-01", tz=tz)
    last_completed_ts = base_prices.index[-1]
    as_of = last_completed_ts + pd.Timedelta(days=1, hours=11, minutes=30)
    today_midnight = as_of.normalize()
    today_intraday = as_of

    prices_with_today_midnight = _make_price_frame(
        closes,
        start="2026-10-01",
        tz=tz,
        extra_last_ts=today_midnight,
        extra_last_close=999.0,
    )
    prices_with_today_intraday_shock = _make_price_frame(
        closes,
        start="2026-10-01",
        tz=tz,
        extra_last_ts=today_intraday,
        extra_last_close=1.0,
    )

    model_path = Path(__file__).resolve().parent.parent / "model" / "pooled_equity_model.json"
    model = DirectionModel.load_from_path(model_path)

    res_clean = prepare_latest_inference_row(base_prices, symbol="AAPL", as_of=as_of)
    res_midnight = prepare_latest_inference_row(
        prices_with_today_midnight, symbol="AAPL", as_of=as_of
    )
    res_shock = prepare_latest_inference_row(
        prices_with_today_intraday_shock, symbol="AAPL", as_of=as_of
    )

    assert res_clean.excluded_today_bars_count == 0
    assert res_midnight.excluded_today_bars_count == 1
    assert res_shock.excluded_today_bars_count == 1
    assert res_midnight.latest_date == last_completed_ts.date().isoformat()
    assert res_shock.latest_date == last_completed_ts.date().isoformat()
    assert res_midnight.latest_close == pytest.approx(closes[-1], abs=1e-12)
    assert res_shock.latest_close == pytest.approx(closes[-1], abs=1e-12)

    assert res_midnight.feature_values == res_clean.feature_values
    assert res_shock.feature_values == res_clean.feature_values

    score_clean = model.predict_up_down_scores(res_clean.feature_row)
    score_midnight = model.predict_up_down_scores(res_midnight.feature_row)
    score_shock = model.predict_up_down_scores(res_shock.feature_row)
    assert score_midnight == score_clean
    assert score_shock == score_clean


def test_causal_features_have_no_future_leakage() -> None:
    closes = [50.0 + i * 0.7 + ((i % 3) - 1) * 0.6 for i in range(40)]
    full = _make_price_frame(closes, start="2026-09-01", tz="UTC")
    f_prefix = compute_pooled_features(full["Close"].iloc[:-1])
    f_full = compute_pooled_features(full["Close"]).iloc[:-1]
    pd.testing.assert_frame_equal(f_prefix, f_full)


def test_minimum_21_completed_bars_boundary() -> None:
    closes_20 = [100.0 + i for i in range(20)]
    prices_20 = _make_price_frame(closes_20, start="2026-11-02", tz="America/New_York")
    as_of = prices_20.index[-1] + pd.Timedelta(days=1)
    with pytest.raises(InsufficientDataError):
        prepare_latest_inference_row(prices_20, symbol="NEWCO", as_of=as_of)

    # 21 rows where the 21st is today (excluded) -> only 20 completed -> fails.
    prices_20_plus_today = _make_price_frame(
        closes_20,
        start="2026-11-02",
        tz="America/New_York",
        extra_last_ts=as_of.normalize(),
        extra_last_close=125.0,
    )
    with pytest.raises(InsufficientDataError):
        prepare_latest_inference_row(prices_20_plus_today, symbol="NEWCO", as_of=as_of)

    # 21 completed bars -> succeeds.
    closes_21 = [100.0 + i for i in range(21)]
    prices_21 = _make_price_frame(closes_21, start="2026-11-02", tz="America/New_York")
    res = prepare_latest_inference_row(
        prices_21, symbol="NEWCO", as_of=prices_21.index[-1] + pd.Timedelta(days=1)
    )
    assert res.completed_bars_count == 21
    assert len(res.feature_values) == 6


def test_nan_or_zero_close_in_window_raises_insufficient_data() -> None:
    closes = [100.0 + i for i in range(25)]
    closes[10] = 0.0
    prices_zero = _make_price_frame(closes, start="2026-10-01", tz="UTC")
    with pytest.raises(InsufficientDataError):
        prepare_latest_inference_row(
            prices_zero, symbol="ZERO", as_of=prices_zero.index[-1] + pd.Timedelta(days=1)
        )

    closes_nan = [100.0 + i for i in range(25)]
    closes_nan[15] = float("nan")
    prices_nan = _make_price_frame(closes_nan, start="2026-10-01", tz="UTC")
    with pytest.raises(InsufficientDataError):
        prepare_latest_inference_row(
            prices_nan, symbol="NANS", as_of=prices_nan.index[-1] + pd.Timedelta(days=1)
        )


def test_stale_data_raises_stale_data_error() -> None:
    closes = [100.0 + i for i in range(30)]
    prices = _make_price_frame(closes, start="2026-09-01", tz="UTC")
    stale_as_of = prices.index[-1] + pd.Timedelta(days=15)
    with pytest.raises(StaleDataError):
        prepare_latest_inference_row(
            prices, symbol="OLDCO", as_of=stale_as_of, max_staleness_days=10
        )


def test_multiindex_columns_and_missing_close_column() -> None:
    closes = [100.0 + i * 0.3 for i in range(25)]
    flat = _make_price_frame(closes, start="2026-10-01", tz="UTC")
    multi = flat.copy()
    multi.columns = pd.MultiIndex.from_product([flat.columns, ["AAPL"]])
    as_of = flat.index[-1] + pd.Timedelta(days=1)

    res_flat = prepare_latest_inference_row(flat, symbol="AAPL", as_of=as_of)
    res_multi = prepare_latest_inference_row(multi, symbol="AAPL", as_of=as_of)
    assert res_multi.feature_values == res_flat.feature_values

    no_close = flat.drop(columns=["Close"])
    with pytest.raises(InsufficientDataError):
        prepare_latest_inference_row(no_close, symbol="AAPL", as_of=as_of)


def test_non_numeric_close_and_dst_boundary_cutoff() -> None:
    dates = pd.bdate_range(start="2026-10-15", end="2026-11-20", tz="America/New_York")
    closes = [120.0 + i * 0.25 for i in range(len(dates))]
    dst_frame = pd.DataFrame({"Close": closes}, index=dates)
    as_of = pd.Timestamp("2026-11-21 10:00:00", tz="America/New_York")
    res = prepare_latest_inference_row(dst_frame, symbol="AAPL", as_of=as_of)
    assert res.latest_date == "2026-11-20"

    corrupt = dst_frame.copy()
    corrupt["Close"] = corrupt["Close"].astype(object)
    corrupt.iloc[-1, corrupt.columns.get_loc("Close")] = "bad_price"
    with pytest.raises(InsufficientDataError):
        prepare_latest_inference_row(corrupt, symbol="AAPL", as_of=as_of)
