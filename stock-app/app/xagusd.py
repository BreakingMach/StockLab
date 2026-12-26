"""Spot XAG/USD research availability status and non-substitution configuration path."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path

from app.config import APP_ROOT

DEFAULT_XAGUSD_MODEL_PATH = APP_ROOT / "model" / "xagusd_spot_model.json"

ALLOWED_XAGUSD_HOSTS: dict[str, str] = {
    "twelvedata": "api.twelvedata.com",
    "alphavantage": "www.alphavantage.co",
    "metalpriceapi": "api.metalpriceapi.com",
    "currencyfreaks": "api.currencyfreaks.com",
    "stooq": "stooq.com",
}


@dataclass(frozen=True)
class SpotProviderOption:
    """Legitimate historical daily spot XAG/USD data provider option requiring credentials."""

    id: str
    name: str
    env_var: str
    host: str
    notes: str


XAGUSD_PROVIDER_OPTIONS: tuple[SpotProviderOption, ...] = (
    SpotProviderOption(
        id="twelvedata",
        name="Twelve Data (XAG/USD 1day time series)",
        env_var="TWELVEDATA_API_KEY",
        host="api.twelvedata.com",
        notes="Requires a Twelve Data account and API key (free tier limits apply).",
    ),
    SpotProviderOption(
        id="alphavantage",
        name="Alpha Vantage (GOLD_SILVER_HISTORY SILVER daily)",
        env_var="ALPHAVANTAGE_API_KEY",
        host="www.alphavantage.co",
        notes="Requires an Alpha Vantage API key (strict free-tier daily quota).",
    ),
    SpotProviderOption(
        id="metalpriceapi",
        name="MetalpriceAPI (historical XAG vs USD)",
        env_var="METALPRICEAPI_API_KEY",
        host="api.metalpriceapi.com",
        notes="Requires a MetalpriceAPI key; bulk multi-year history typically requires a paid tier.",
    ),
    SpotProviderOption(
        id="currencyfreaks_keyed",
        name="CurrencyFreaks (keyed end-of-day market rate — commercial review required)",
        env_var="CURRENCYFREAKS_API_KEY",
        host="api.currencyfreaks.com",
        notes=(
            "Free unauthenticated Open Rates returns one blended official-source/central-bank "
            "daily reference rate per day strictly for personal and non-commercial projects "
            "(distinct from live or continuous market spot XAG/USD); commercial use requires a "
            "paid API key plan, end-of-day market rate verification, and USD-per-ounce inversion."
        ),
    ),
    SpotProviderOption(
        id="stooq",
        name="Stooq (authorized CSV download apikey)",
        env_var="STOOQ_API_KEY",
        host="stooq.com",
        notes="Direct keyless CSV downloads now prompt for verification/apikey; requires an authorized key.",
    ),
)


@dataclass(frozen=True)
class XagUsdStatus:
    """Honest unavailability and configuration requirements for spot XAG/USD scoring."""

    symbol: str
    status: str  # "configuration_required"
    score_available: bool
    reason: str
    non_substitution_policy: str
    configured_provider: str | None
    has_provider_key: bool
    has_separate_silver_model: bool
    requirements: tuple[str, ...]
    provider_options: tuple[SpotProviderOption, ...]

    def to_api_dict(self) -> dict[str, object]:
        """Serialize spot XAG/USD status into JSON-safe dict."""
        return {
            "symbol": self.symbol,
            "status": self.status,
            "score_available": self.score_available,
            "reason": self.reason,
            "non_substitution_policy": self.non_substitution_policy,
            "configured_provider": self.configured_provider,
            "has_provider_key": self.has_provider_key,
            "has_separate_silver_model": self.has_separate_silver_model,
            "requirements": list(self.requirements),
            "provider_options": [asdict(opt) for opt in self.provider_options],
        }


def inspect_xagusd_status() -> XagUsdStatus:
    """Inspect whether genuine spot XAG/USD provider credentials and model exist."""
    configured_provider = os.environ.get("XAGUSD_PROVIDER", "").strip().lower() or None

    detected_key = False
    for opt in XAGUSD_PROVIDER_OPTIONS:
        if os.environ.get(opt.env_var, "").strip():
            detected_key = True
            if configured_provider is None:
                configured_provider = opt.id

    raw_model_path = os.environ.get("XAGUSD_MODEL_PATH", "").strip()
    silver_model_path = (
        Path(raw_model_path) if raw_model_path else DEFAULT_XAGUSD_MODEL_PATH
    )
    has_model = silver_model_path.exists() and silver_model_path.is_file()

    missing_items: list[str] = []
    if not detected_key:
        missing_items.append(
            "Configure an authorized historical daily spot XAG/USD provider API key "
            "(for example, TWELVEDATA_API_KEY, ALPHAVANTAGE_API_KEY, METALPRICEAPI_API_KEY, "
            "CURRENCYFREAKS_API_KEY, or STOOQ_API_KEY)."
        )
    if not has_model:
        missing_items.append(
            "Train and validate a separate spot-silver next-session model on >= 300 completed "
            "daily spot bars using a chronological holdout with a 1-row gap, reporting sample "
            "dates, accuracy, majority baseline, log loss, and Brier calibration (save to "
            "model/xagusd_spot_model.json or set XAGUSD_MODEL_PATH)."
        )
    if not missing_items:
        missing_items.append(
            "Live spot-silver scoring runtime remains unconfigured until an external historical "
            "spot adapter is reviewed, verified, and enabled with authorized credentials."
        )

    reason = (
        "No verified spot XAG/USD score is available. Yahoo Finance XAGUSD=X returned 404; "
        "Stooq CSV downloads require an API key/verification; CurrencyFreaks Open Rates "
        "(sampled at 2015-01-02 USD-base XAG=0.062837) returns one blended official-source / "
        "central-bank daily reference rate per day strictly for personal and non-commercial "
        "projects (commercial use requires an API key plan), which is distinct from live or "
        "continuous market spot XAG/USD; and no keyed spot provider is configured locally."
    )
    if detected_key and not has_model:
        reason = (
            f"Provider key detected ({configured_provider}), but no separately trained spot "
            "XAG/USD model artifact exists. The equities model is never applied to silver."
        )

    return XagUsdStatus(
        symbol="XAG/USD",
        status="configuration_required",
        score_available=False,
        reason=reason,
        non_substitution_policy=(
            "Never substitutes silver futures (SI=F), silver ETFs (SLV), blended official-"
            "source/central-bank reference rates, or the 4-equity XGBoost model "
            "(pooled_equity_model.json) for live or market spot XAG/USD."
        ),
        configured_provider=configured_provider,
        has_provider_key=detected_key,
        has_separate_silver_model=has_model,
        requirements=tuple(missing_items),
        provider_options=XAGUSD_PROVIDER_OPTIONS,
    )
