"""Application configuration, constants, and model provenance metadata."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_PATH = APP_ROOT / "model" / "pooled_equity_model.json"

FEATURE_COLUMNS: tuple[str, ...] = (
    "return_1",
    "return_5",
    "return_20",
    "close_vs_ma_5",
    "close_vs_ma_20",
    "volatility_20",
)


@dataclass(frozen=True)
class FeatureSpec:
    """Metadata describing one input feature of the pooled equity model."""

    name: str
    label: str
    formula: str


FEATURE_SPECS: tuple[FeatureSpec, ...] = (
    FeatureSpec(
        name="return_1",
        label="1-day return",
        formula="close.pct_change(1, fill_method=None)",
    ),
    FeatureSpec(
        name="return_5",
        label="5-day return",
        formula="close.pct_change(5, fill_method=None)",
    ),
    FeatureSpec(
        name="return_20",
        label="20-day return",
        formula="close.pct_change(20, fill_method=None)",
    ),
    FeatureSpec(
        name="close_vs_ma_5",
        label="Close vs 5-day SMA",
        formula="close / close.rolling(5).mean() - 1",
    ),
    FeatureSpec(
        name="close_vs_ma_20",
        label="Close vs 20-day SMA",
        formula="close / close.rolling(20).mean() - 1",
    ),
    FeatureSpec(
        name="volatility_20",
        label="20-day return volatility",
        formula="return_1.rolling(20).std()",
    ),
)

TRAIN_SYMBOLS: tuple[str, ...] = ("MSFT", "JPM", "INFY.NS", "HINDCOPPER.NS")
UNSEEN_EVAL_SYMBOLS: tuple[str, ...] = ("AAPL", "RELIANCE.NS")
EXAMPLE_SYMBOLS: tuple[str, ...] = (
    "AAPL",
    "MSFT",
    "JPM",
    "INFY.NS",
    "RELIANCE.NS",
    "HINDCOPPER.NS",
)

MIN_COMPLETED_BARS = 21
DEFAULT_HISTORY_PERIOD = "6mo"
DEFAULT_MAX_STALENESS_DAYS = 10
MAX_SPARKLINE_BARS = 60
MAX_CHART_BARS = 140

DISCLAIMER_HEADLINE = "Experimental Research Only — Not Trading Advice"
DISCLAIMER_SCORE_LABEL = (
    "Uncalibrated experimental model score (not a calibrated probability, price forecast, "
    "or investment recommendation)."
)
GENERALIZATION_WARNING = (
    "Generalization is unproven: 2024+ tests were 50.0% vs 51.38% majority baseline "
    "in the saved notebook run (51.35% in earlier summary) on seen symbols, and 49.8% "
    "vs 51.68% majority baseline on unseen symbols."
)
NON_SUBSTITUTION_NOTICE = (
    "Yahoo Finance equities only. Instruments are never substituted (for example, XAGUSD "
    "spot was unavailable from the tested Yahoo endpoint and is never mapped to futures, "
    "ETFs, or another proxy)."
)

MODEL_PROVENANCE: dict[str, object] = {
    "model_file": "pooled_equity_model.json",
    "target": "next-session adjusted close return > 0 (close.shift(-1) / close - 1 > 0)",
    "adjustment": "Yahoo Finance daily bars via yfinance with auto_adjust=True",
    "features_in_order": list(FEATURE_COLUMNS),
    "train_symbols": list(TRAIN_SYMBOLS),
    "unseen_eval_symbols": list(UNSEEN_EVAL_SYMBOLS),
    "refit_rows": 10862,
    "refit_through": "2026-12-23",
    "evaluation_2024_plus": {
        "summary": GENERALIZATION_WARNING,
        "seen_symbols": {
            "accuracy_pct": 50.0,
            "majority_baseline_pct": 51.35,
            "notebook_rows": 2968,
            "notebook_accuracy": 0.5,
            "notebook_majority_baseline": 0.5138140161725068,
            "log_loss": 0.6973137198308204,
            "brier_score": 0.25205526282130697,
        },
        "unseen_symbols": {
            "accuracy_pct": 49.8,
            "majority_baseline_pct": 51.68,
            "notebook_rows": 1484,
            "notebook_accuracy": 0.49797843665768193,
            "notebook_majority_baseline": 0.5168463611859838,
            "log_loss": 0.698386914760994,
            "brier_score": 0.25252640476102467,
        },
    },
}


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables with safe defaults."""

    model_path: Path
    max_staleness_days: int
    history_period: str


def get_settings() -> Settings:
    """Return runtime application settings."""
    raw_model_path = os.environ.get("STOCK_APP_MODEL_PATH", "").strip()
    model_path = Path(raw_model_path) if raw_model_path else DEFAULT_MODEL_PATH

    raw_staleness = os.environ.get("STOCK_APP_MAX_STALENESS_DAYS", "").strip()
    try:
        max_staleness_days = (
            int(raw_staleness) if raw_staleness else DEFAULT_MAX_STALENESS_DAYS
        )
    except ValueError:
        max_staleness_days = DEFAULT_MAX_STALENESS_DAYS
    if max_staleness_days < 1:
        max_staleness_days = DEFAULT_MAX_STALENESS_DAYS

    history_period = (
        os.environ.get("STOCK_APP_HISTORY_PERIOD", DEFAULT_HISTORY_PERIOD).strip()
        or DEFAULT_HISTORY_PERIOD
    )
    return Settings(
        model_path=model_path,
        max_staleness_days=max_staleness_days,
        history_period=history_period,
    )
