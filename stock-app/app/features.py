"""Exact reproduction of the pooled equity model's feature and target pipeline."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.config import (
    DEFAULT_MAX_STALENESS_DAYS,
    FEATURE_COLUMNS,
    MAX_CHART_BARS,
    MIN_COMPLETED_BARS,
)
from app.errors import InsufficientDataError, StaleDataError


@dataclass(frozen=True)
class PricePoint:
    """Single completed daily adjusted-close data point."""

    date: str
    close: float


@dataclass(frozen=True)
class OhlcBar:
    """Single completed daily adjusted OHLCV bar with model moving-average context."""

    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float | None
    change_pct: float | None
    ma_5: float | None
    ma_20: float | None


@dataclass(frozen=True)
class InferenceFeatureResult:
    """Validated latest completed-bar features and chart context for scoring."""

    feature_row: pd.DataFrame
    feature_values: dict[str, float]
    latest_date: str
    latest_close: float
    completed_bars_count: int
    excluded_today_bars_count: int
    age_days: int
    recent_series: tuple[PricePoint, ...]
    ohlc_bars: tuple[OhlcBar, ...]
    ohlc_available: bool
    skipped_ohlc_bars: int
    has_volume: bool


def _resolve_cutoff(index: pd.DatetimeIndex, as_of: pd.Timestamp | None) -> pd.Timestamp:
    """Return midnight today in the index timezone so incomplete today bars are excluded."""
    if as_of is None:
        return pd.Timestamp.now(tz=index.tz).normalize()

    ts = pd.Timestamp(as_of)
    if index.tz is not None:
        if ts.tzinfo is None:
            ts = ts.tz_localize(index.tz)
        else:
            ts = ts.tz_convert(index.tz)
    elif ts.tzinfo is not None:
        ts = ts.tz_localize(None)
    return ts.normalize()


def normalize_price_frame(prices: pd.DataFrame) -> pd.DataFrame:
    """Validate, flatten if needed, deduplicate, and chronologically sort price rows."""
    if prices is None or not isinstance(prices, pd.DataFrame) or prices.empty:
        raise InsufficientDataError("No historical price rows were returned.")

    df = prices.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    if "Close" not in df.columns:
        raise InsufficientDataError(
            "Returned market data did not include an adjusted 'Close' column."
        )

    if not isinstance(df.index, pd.DatetimeIndex):
        try:
            df.index = pd.to_datetime(df.index)
        except Exception as exc:
            raise InsufficientDataError(
                "Returned price history did not have valid dates."
            ) from exc

    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


def filter_completed_bars(
    prices: pd.DataFrame, *, as_of: pd.Timestamp | None = None
) -> tuple[pd.DataFrame, pd.Timestamp, int]:
    """Exclude any bar on or after today's midnight in the symbol's timezone."""
    normalized = normalize_price_frame(prices)
    cutoff = _resolve_cutoff(normalized.index, as_of)
    if "latest" in prices.attrs and as_of is None:
        cutoff = pd.Timestamp(prices.attrs["latest"], tz=normalized.index.tz) + pd.DateOffset(days=1)
    completed = normalized[normalized.index < cutoff]
    excluded_count = len(normalized) - len(completed)
    return completed, cutoff, excluded_count


def compute_pooled_features(close: pd.Series) -> pd.DataFrame:
    """Compute the exact 6 features in exact order from the pooled training cell.

    Reproduces pooled-equity-research-draft.ipynb cell 3 (execution_count=5):
      - return_1: close.pct_change(1, fill_method=None)
      - return_5: close.pct_change(5, fill_method=None)
      - return_20: close.pct_change(20, fill_method=None)
      - close_vs_ma_5: close / close.rolling(5).mean() - 1
      - close_vs_ma_20: close / close.rolling(20).mean() - 1
      - volatility_20: f['return_1'].rolling(20).std()
    """
    close_float = close.astype(float)
    features = pd.DataFrame(index=close_float.index)
    features["return_1"] = close_float.pct_change(1, fill_method=None)
    features["return_5"] = close_float.pct_change(5, fill_method=None)
    features["return_20"] = close_float.pct_change(20, fill_method=None)
    features["close_vs_ma_5"] = close_float / close_float.rolling(5).mean() - 1
    features["close_vs_ma_20"] = close_float / close_float.rolling(20).mean() - 1
    features["volatility_20"] = features["return_1"].rolling(20).std()
    features = features.replace([np.inf, -np.inf], np.nan)
    return features[list(FEATURE_COLUMNS)]


def compute_training_target(close: pd.Series) -> pd.DataFrame:
    """Compute the exact training target from the pooled training cell (not used in inference)."""
    close_float = close.astype(float)
    forward_return = close_float.shift(-1) / close_float - 1
    target = (forward_return > 0).astype(int)
    return pd.DataFrame(
        {"forward_return": forward_return, "target": target}, index=close_float.index
    )


def _optional_float(val: object) -> float | None:
    """Return finite float or None."""
    try:
        num = float(val)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return num if np.isfinite(num) else None


def _extract_completed_ohlc_bars(
    completed: pd.DataFrame,
    close: pd.Series,
    ret_1: pd.Series,
    ma_5: pd.Series,
    ma_20: pd.Series,
) -> tuple[tuple[OhlcBar, ...], bool, int, bool]:
    """Extract validated completed OHLCV bars without inventing missing prices."""
    if not {"Open", "High", "Low"}.issubset(completed.columns):
        return (), False, 0, False

    tail_len = min(len(completed), MAX_CHART_BARS)
    start_pos = len(completed) - tail_len
    open_s = pd.to_numeric(completed["Open"], errors="coerce").astype(float)
    high_s = pd.to_numeric(completed["High"], errors="coerce").astype(float)
    low_s = pd.to_numeric(completed["Low"], errors="coerce").astype(float)
    vol_s = (
        pd.to_numeric(completed["Volume"], errors="coerce").astype(float)
        if "Volume" in completed.columns
        else None
    )

    bars: list[OhlcBar] = []
    skipped = 0
    any_volume = False

    for pos in range(start_pos, len(completed)):
        o = float(open_s.iloc[pos])
        h = float(high_s.iloc[pos])
        low_v = float(low_s.iloc[pos])
        c = float(close.iloc[pos])

        if not (
            np.isfinite(o)
            and np.isfinite(h)
            and np.isfinite(low_v)
            and np.isfinite(c)
            and o > 0.0
            and h > 0.0
            and low_v > 0.0
            and c > 0.0
        ):
            skipped += 1
            continue

        scale_tol = 1e-6 * max(h, o, c, 1.0)
        if h < low_v - scale_tol or h < max(o, c) - scale_tol or low_v > min(o, c) + scale_tol:
            skipped += 1
            continue

        vol_val: float | None = None
        if vol_s is not None:
            raw_vol = float(vol_s.iloc[pos])
            if np.isfinite(raw_vol) and raw_vol >= 0.0:
                vol_val = raw_vol
                if raw_vol > 0.0:
                    any_volume = True

        bars.append(
            OhlcBar(
                date=completed.index[pos].date().isoformat(),
                open=o,
                high=max(o, h, low_v, c),
                low=min(o, h, low_v, c),
                close=c,
                volume=vol_val,
                change_pct=_optional_float(ret_1.iloc[pos]),
                ma_5=_optional_float(ma_5.iloc[pos]),
                ma_20=_optional_float(ma_20.iloc[pos]),
            )
        )

    if len(bars) < 2:
        return (), False, skipped, False
    return tuple(bars), True, skipped, any_volume


def prepare_latest_inference_row(
    prices: pd.DataFrame,
    *,
    symbol: str,
    as_of: pd.Timestamp | None = None,
    max_staleness_days: int = DEFAULT_MAX_STALENESS_DAYS,
) -> InferenceFeatureResult:
    """Build and validate the latest completed-session feature row without lookahead."""
    completed, cutoff, excluded_count = filter_completed_bars(prices, as_of=as_of)

    if completed.empty:
        raise InsufficientDataError(
            f"No completed daily bars are available for {symbol} prior to {cutoff.date()}."
        )

    if len(completed) < MIN_COMPLETED_BARS:
        raise InsufficientDataError(
            f"Insufficient completed history for {symbol}: found {len(completed)} "
            f"completed daily bar(s), but at least {MIN_COMPLETED_BARS} are required to "
            "compute 20-day return and volatility features."
        )

    try:
        close = completed["Close"].astype(float)
    except (TypeError, ValueError) as exc:
        raise InsufficientDataError(
            f"Returned 'Close' values for {symbol} could not be parsed as numeric prices."
        ) from exc

    features = compute_pooled_features(close)
    latest_row = features[list(FEATURE_COLUMNS)].tail(1)
    latest_close = float(close.iloc[-1])

    if (
        latest_row.isna().any(axis=None)
        or not np.isfinite(latest_close)
        or latest_close <= 0.0
    ):
        raise InsufficientDataError(
            f"Latest 21-session window for {symbol} contains missing or non-positive "
            "adjusted close values, so the 6 model features cannot be computed cleanly."
        )

    latest_date_obj = features.index[-1].date()
    age_days = (cutoff.date() - latest_date_obj).days
    if age_days > max_staleness_days:
        raise StaleDataError(
            f"Latest completed daily bar for {symbol} is from {latest_date_obj.isoformat()} "
            f"({age_days} calendar days old, exceeding the {max_staleness_days}-day limit). "
            "The symbol may be delisted, suspended, or unavailable."
        )

    feature_values = {
        col: float(latest_row[col].iloc[0]) for col in FEATURE_COLUMNS
    }

    tail_close = close.dropna().tail(MAX_CHART_BARS)
    recent_series = tuple(
        PricePoint(date=idx.date().isoformat(), close=float(val))
        for idx, val in tail_close.items()
        if np.isfinite(val)
    )

    ma_5_series = close.rolling(5).mean()
    ma_20_series = close.rolling(20).mean()
    ohlc_bars, ohlc_available, skipped_ohlc, has_volume = _extract_completed_ohlc_bars(
        completed,
        close,
        features["return_1"],
        ma_5_series,
        ma_20_series,
    )

    return InferenceFeatureResult(
        feature_row=latest_row,
        feature_values=feature_values,
        latest_date=latest_date_obj.isoformat(),
        latest_close=latest_close,
        completed_bars_count=len(completed),
        excluded_today_bars_count=excluded_count,
        age_days=age_days,
        recent_series=recent_series,
        ohlc_bars=ohlc_bars,
        ohlc_available=ohlc_available,
        skipped_ohlc_bars=skipped_ohlc,
        has_volume=has_volume,
    )


def prepare_chart_history(prices: pd.DataFrame, *, symbol: str,
                          as_of: pd.Timestamp | None = None,
                          max_staleness_days: int = DEFAULT_MAX_STALENESS_DAYS
                          ) -> tuple[InferenceFeatureResult, str | None]:
    """Historical chart inputs independent of any model's feature requirements.

    Invalid close rows and invalid OHLC candles are omitted, not imputed.
    The latest valid historical date is exposed even if the provider supplied
    a newer incomplete row; a forecast must still use its own stricter checks.
    """
    completed, cutoff, excluded = filter_completed_bars(prices, as_of=as_of)
    close = pd.to_numeric(completed["Close"], errors="coerce").where(lambda c: (c > 0) & np.isfinite(c))
    valid = close.dropna()
    if len(valid) < 2:
        raise InsufficientDataError(f"No usable completed historical price window for {symbol}.")
    latest = valid.index[-1].date()
    age = (cutoff.date() - latest).days
    delayed = age > max_staleness_days
    features = compute_pooled_features(close)
    ohlc, available, skipped, volume = _extract_completed_ohlc_bars(
        completed, close, features["return_1"], close.rolling(5).mean(), close.rolling(20).mean())
    # Do not display a misleading candle chart ending before the latest valid close.
    if available and ohlc[-1].date != latest.isoformat():
        ohlc, available, volume = (), False, False
    invalid = int(close.isna().sum())
    note = (f"{invalid} provider row(s) with missing/invalid adjusted closes were excluded from the historical chart. "
            f"Last valid close: {latest.isoformat()}; provider rows extend to {completed.index[-1].date().isoformat()}. "
            "No missing values were filled.") if invalid else None
    if delayed:
        note = f"Delayed historical chart. Latest valid bar is {latest}. " + (note or "")
    series = tuple(PricePoint(idx.date().isoformat(), float(val)) for idx, val in valid.tail(MAX_CHART_BARS).items())
    latest_features = features.loc[[valid.index[-1]]]
    feature_values = {col: float(x) for col, x in latest_features.iloc[0].items() if np.isfinite(x)}
    return InferenceFeatureResult(latest_features, feature_values, latest.isoformat(),
                                  float(valid.iloc[-1]), len(valid), excluded, age,
                                  series, ohlc, available, skipped, volume), note
