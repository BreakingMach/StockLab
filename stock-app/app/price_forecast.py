"""StockLab V3: frozen Kaggle Ridge return-regression candidate.

The artifact stores plain numeric parameters, not executable pickle data.
Missing input is reported, never interpolated. News is contextual, not a model input.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.errors import InsufficientDataError, StaleDataError, UnsupportedInstrumentError
from app.features import filter_completed_bars

PRICE_MODEL_PATH = Path(__file__).resolve().parent.parent / "model" / "price_v3.json"
PRICE_FEATURES = (
    "ret_1", "ret_5", "ret_20", "ret_60", "ret_252", "ma_5", "ma_20", "ma_50",
    "ma_200", "vol_5", "vol_20", "vol_60", "vol_252", "rsi_14", "drawdown_252",
    "volume_ratio", "intraday_range", "india",
)
HISTORY_PERIOD = "2y"
PRICE_MODEL_NOTICE = (
    "Experimental adjusted-close estimate, not a live quote or trading recommendation. "
    "The model has no statistically reliable advantage over the last-close reference. "
    "The next session after the displayed price date may already be underway or finished. "
    "News sentiment is descriptive and does not change the numerical price estimate."
)
def market_for_symbol(symbol: str) -> str:
    if symbol.endswith((".NS", ".BO")):
        return "India"
    if "." in symbol:
        raise UnsupportedInstrumentError("V3 price model supports US, NSE and BSE equities only.")
    return "US"

def build_price_features(prices: pd.DataFrame, market: str) -> pd.DataFrame:
    required = {"Close", "High", "Low", "Volume"}
    if prices.columns.has_duplicates or not required.issubset(prices.columns):
        raise InsufficientDataError("V3 needs adjusted closes, highs, lows and volume, plus 253 completed sessions.")
    c = pd.to_numeric(prices.Close, errors="coerce").where(lambda x: x > 0)
    v = pd.to_numeric(prices.Volume, errors="coerce").where(lambda x: x > 0)
    high = pd.to_numeric(prices.High, errors="coerce").where(lambda x: x > 0)
    low = pd.to_numeric(prices.Low, errors="coerce").where(lambda x: x > 0)
    f = pd.DataFrame({"close": c}, index=prices.index)
    for n in (1, 5, 20, 60, 252):
        f[f"ret_{n}"] = c.pct_change(n, fill_method=None)
    for n in (5, 20, 50, 200):
        f[f"ma_{n}"] = c / c.rolling(n).mean() - 1
    for n in (5, 20, 60, 252):
        f[f"vol_{n}"] = f.ret_1.rolling(n).std()
    d = c.diff()
    f["rsi_14"] = d.clip(lower=0).rolling(14).sum() / d.abs().rolling(14).sum().replace(0, np.nan)
    f["drawdown_252"] = c / c.rolling(252).max() - 1
    f["volume_ratio"] = np.log(v / v.rolling(20).median())
    f["intraday_range"] = ((high - low) / c).where((high >= low) & (high >= c) & (low <= c))
    f["india"] = float(market == "India")
    return f.replace([np.inf, -np.inf], np.nan)

class PriceForecastModel:
    def __init__(self, path: Path = PRICE_MODEL_PATH):
        self.artifact = json.loads(path.read_text(encoding="utf-8"))
        if (tuple(self.artifact["feature_names"]) != PRICE_FEATURES
                or tuple(self.artifact["report"]["features"]) != PRICE_FEATURES
                or self.artifact["report"]["selected"] != "ridge"):
            raise ValueError("Unexpected V3 feature order")
        self.mean = np.array(self.artifact["scaler_mean"], dtype=float)
        self.scale = np.array(self.artifact["scaler_scale"], dtype=float)
        self.coef = np.array(self.artifact["coef"], dtype=float)
        self.intercept = float(self.artifact["intercept"])
        self.weight = float(self.artifact["report"]["weight"])
        if not all(x.shape == (len(PRICE_FEATURES),) and np.isfinite(x).all()
                   for x in (self.mean, self.scale, self.coef)):
            raise ValueError("Invalid V3 coefficient shape or value")
        if not (self.scale > 0).all() or not np.isfinite(self.intercept) or not 0 <= self.weight <= 1:
            raise ValueError("Invalid V3 scaling or intercept")
        for kind in ("candidate_interval", "baseline_interval"):
            if not all(np.isfinite(self.artifact[kind][m]) and self.artifact[kind][m] > 0 for m in ("US", "India")):
                raise ValueError("Invalid V3 calibration interval")

    def predict(self, prices: pd.DataFrame, symbol: str, *, as_of: pd.Timestamp | None = None,
                max_staleness_days: int = 7) -> dict[str, Any]:
        market = market_for_symbol(symbol)
        completed, cutoff, excluded = filter_completed_bars(prices, as_of=as_of)
        if len(completed) < 253:
            raise InsufficientDataError(f"{symbol} needs at least 253 completed daily bars for V3; found {len(completed)}.")
        if "latest" in prices.attrs:
            from .sessions import validate_window
            validate_window(completed)
        f = build_price_features(completed, market)
        row = f.iloc[-1]
        values = row[list(PRICE_FEATURES)].to_numpy(dtype=float)
        close = float(row["close"])
        latest = f.index[-1].date()
        if not np.isfinite(values).all() or not np.isfinite(close) or close <= 0:
            valid = f.dropna(subset=list(PRICE_FEATURES) + ["close"])
            last_valid = str(valid.index[-1].date()) if len(valid) else "none"
            raise InsufficientDataError(
                f"V3 cannot score {symbol}: the latest required market-data window is incomplete or invalid "
                f"(provider date {latest}; last valid feature date: {last_valid}). No price forecast was fabricated."
            )
        age = (cutoff.date() - latest).days
        if age > min(max_staleness_days, 7):
            raise StaleDataError(f"Latest valid bar for {symbol} is {latest} ({age} days old). V3 forecast withheld.")
        impacts = self.weight * ((values - self.mean) / self.scale) * self.coef
        change = float(self.weight * self.intercept + impacts.sum())
        if not np.isfinite(change) or change <= -1:
            raise InsufficientDataError("Model estimate falls outside the valid price domain.")
        candidate = close * (1 + change)
        vol = max(float(row.vol_20), .002)
        q = float(self.artifact["candidate_interval"][market])
        baseline_q = float(self.artifact["baseline_interval"][market])
        ranked = sorted(zip(PRICE_FEATURES, impacts), key=lambda kv: abs(kv[1]), reverse=True)
        return {
            "symbol": symbol, "model": "StockLab V3 Ridge", "market": market,
            "currency": "INR" if market == "India" else "USD",
            "forecast_session": prices.attrs.get("following"),
            "position_52w": float((close-completed.Close.tail(252).min()) / max(1e-10, completed.Close.tail(252).max()-completed.Close.tail(252).min())),
            "latest_data_date": str(latest), "completed_bars_used": len(completed),
            "excluded_today_bars": excluded, "latest_adjusted_close": close,
            "candidate_next_close": candidate, "candidate_return_pct": 100 * change,
            "reference_next_close": close, "reference_type": "last_close_baseline",
            "nominal_interval_coverage": .8,
            "candidate_range": [max(0., candidate - close*q*vol), candidate + close*q*vol],
            "reference_range": [max(0., close*(1-baseline_q*vol)), close*(1+baseline_q*vol)],
            "year_return_pct": 100*float(row.ret_252),
            "moving_averages": {str(n): close/(1+float(row[f"ma_{n}"])) for n in (5,20,50,200)},
            "rsi_14": 100*float(row.rsi_14), "volatility_20_pct": 100*float(row.vol_20),
            "features": {k: float(row[k]) for k in PRICE_FEATURES},
            "contributions_bps": [{"feature": k, "bps": 10000*float(v)} for k,v in ranked],
            "intercept_bps": 10000*self.weight*self.intercept,
            "prospective_gate": bool(self.artifact["report"]["prospective_gate"]),
            "news_numeric_effect": None, "notice": PRICE_MODEL_NOTICE,
            "audit": self.artifact["provenance"],
        }
