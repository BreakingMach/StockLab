"""Ticker validation, strict non-substitution checks, and yfinance fetcher."""

from __future__ import annotations

import re
from typing import Protocol

import pandas as pd

from app.config import DEFAULT_HISTORY_PERIOD
from app.errors import (
    DataProviderError,
    DataProviderUnavailableError,
    InvalidSymbolError,
    SymbolNotFoundError,
    UnsupportedInstrumentError,
)

# Equity ticker grammar: letters/digits with optional exchange suffix or share-class dash.
_SYMBOL_PATTERN = re.compile(r"^[A-Z0-9](?:[A-Z0-9.&\-]{0,18}[A-Z0-9])?$")

_CRYPTO_QUOTE_PATTERN = re.compile(
    r"^[A-Z0-9]+-(?:USD|EUR|GBP|JPY|INR|AUD|CAD|CHF|USDT|USDC|BTC|ETH)$"
)

_ISO_CCY_OR_METAL = (
    r"(?:XAG|XAU|XPT|XPD|USD|EUR|GBP|JPY|INR|CHF|AUD|CAD|NZD|SGD|HKD|CNY|CNH|KRW|MXN|ZAR|SEK|NOK)"
)
_SIX_LETTER_FX_METAL = re.compile(rf"^{_ISO_CCY_OR_METAL}{_ISO_CCY_OR_METAL}$")
_SLASH_PAIR = re.compile(rf"^{_ISO_CCY_OR_METAL}/{_ISO_CCY_OR_METAL}$")

_DISALLOWED_SPOT_METALS = {
    "XAGUSD",
    "XAUUSD",
    "XPTUSD",
    "XPDUSD",
    "XAG/USD",
    "XAU/USD",
    "XAGUSD=X",
    "XAUUSD=X",
    "XAG=X",
    "XAU=X",
}

_NON_EQUITY_QUOTE_TYPES = {
    "CURRENCY",
    "FUTURE",
    "INDEX",
    "CRYPTOCURRENCY",
    "OPTION",
}


class HistoryFetcher(Protocol):
    """Protocol for fetching daily adjusted price history for a Yahoo symbol."""

    def fetch_daily_history(self, symbol: str, *, period: str) -> pd.DataFrame:
        """Return a daily OHLCV DataFrame (auto_adjust=True) for symbol."""


def validate_equity_symbol(raw_symbol: str) -> str:
    """Validate and normalize a Yahoo Finance equity ticker without substituting."""
    symbol = (raw_symbol or "").strip().upper()
    if not symbol:
        raise InvalidSymbolError(
            "Enter a Yahoo Finance equity ticker symbol (for example, AAPL, MSFT, or INFY.NS)."
        )

    if symbol in {"XAGUSD", "XAG/USD", "XAGUSD=X", "XAG=X"}:
        raise UnsupportedInstrumentError(
            "XAGUSD spot was unavailable from the tested Yahoo endpoint and is not supported. "
            "This app accepts equity tickers only and never substitutes another instrument "
            "(such as silver futures SI=F or ETFs like SLV)."
        )

    if (
        symbol in _DISALLOWED_SPOT_METALS
        or _SIX_LETTER_FX_METAL.fullmatch(symbol)
        or _SLASH_PAIR.fullmatch(symbol)
        or symbol.endswith("=X")
    ):
        raise UnsupportedInstrumentError(
            f"{symbol} appears to be a spot FX or precious-metal symbol, which is not supported. "
            "This app accepts Yahoo Finance equity symbols only and never substitutes instruments."
        )

    if symbol.endswith("=F"):
        raise UnsupportedInstrumentError(
            f"{symbol} is a futures contract, which is not supported. "
            "This app accepts Yahoo Finance equity symbols only and never substitutes instruments."
        )

    if symbol.startswith("^"):
        raise UnsupportedInstrumentError(
            f"{symbol} is a market index, which is not supported. "
            "This app accepts Yahoo Finance equity symbols only and never substitutes instruments."
        )

    if _CRYPTO_QUOTE_PATTERN.fullmatch(symbol):
        raise UnsupportedInstrumentError(
            f"{symbol} appears to be a cryptocurrency pair, which is not supported. "
            "This app accepts Yahoo Finance equity symbols only and never substitutes instruments."
        )

    if ".." in symbol or "--" in symbol or not _SYMBOL_PATTERN.fullmatch(symbol):
        raise InvalidSymbolError(
            f"'{symbol}' is not a valid Yahoo Finance equity ticker format. "
            "Use letters, numbers, '.' for exchange suffixes (e.g., INFY.NS), "
            "or '-' for share classes (e.g., BRK-B)."
        )

    return symbol


class YFinanceHistoryFetcher:
    """Fetches daily auto-adjusted price history from Yahoo Finance via yfinance."""

    def fetch_daily_history(self, symbol, *, period=DEFAULT_HISTORY_PERIOD):
        import os
        key = os.getenv("TIINGO_TOKEN") if "." not in symbol else None
        try:
            frame = self._yahoo(symbol, period=period)
        except (DataProviderError, SymbolNotFoundError):
            if not key:
                raise
            return self._tiingo(symbol, key)
        if key and (frame.empty or frame.Close.tail(1).isna().any()
                    or str(frame.index[-1].date()) < frame.attrs["latest"]):
            try:
                return self._tiingo(symbol, key)
            except DataProviderError:
                pass
        frame.attrs["source"] = "Yahoo Finance"
        return frame

    @staticmethod
    def _tiingo(symbol, key):
        import requests
        from .sessions import tag
        try:
            url = "https://api.tiingo.com/tiingo/daily/" + validate_equity_symbol(symbol)
            headers = {"Authorization":"Token "+key}
            def get(path, params=None):
                response = requests.get(path, headers=headers, params=params, timeout=(2,5), allow_redirects=False)
                response.raise_for_status()
                return response.json()
            info = get(url)
            if info["ticker"] != symbol or info["exchangeCode"] not in ("NYSE","NASDAQ","AMEX") or info.get("currencyCode") != "USD":
                raise ValueError()
            start = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=740)
            rows = pd.DataFrame(get(url+"/prices", {"startDate":str(start.date())}))
            rows.index = pd.to_datetime(rows.date.str[:10]).dt.tz_localize("America/New_York")
            frame = rows[["adjOpen","adjHigh","adjLow","adjClose","volume","splitFactor"]].copy()
            frame.columns = ["Open","High","Low","Close","Volume","Stock Splits"]
            frame.attrs["source"] = "Tiingo"
            return tag(frame.sort_index(), symbol, dict(currency="USD",exchangeTimezoneName="America/New_York",longName=info["name"]))
        except Exception:
            raise DataProviderError("Alternative adjusted history unavailable.") from None

    def _yahoo(
        self, symbol: str, *, period: str = DEFAULT_HISTORY_PERIOD
    ) -> pd.DataFrame:
        """Fetch daily history with auto_adjust=True via yfinance.Ticker(symbol).history."""
        try:
            import yfinance as yf
        except ImportError as exc:
            raise DataProviderUnavailableError(
                "yfinance is not installed in the active Python environment. "
                "Install requirements.txt to enable live Yahoo Finance data fetching."
            ) from exc

        try:
            ticker = yf.Ticker(symbol)
            for attempt in range(2):
                try:
                    prices = ticker.history(period=period, auto_adjust=True, timeout=6)
                    if prices is not None and not prices.empty:
                        break
                except Exception:
                    if attempt:
                        raise
        except Exception as exc:
            raise DataProviderError(
                f"Failed to fetch daily history for {symbol} from Yahoo Finance.",
                detail=str(exc),
            ) from exc

        metadata = getattr(ticker, "history_metadata", None)
        if isinstance(metadata, dict):
            instrument_type = str(metadata.get("instrumentType", "")).upper()
            if instrument_type in _NON_EQUITY_QUOTE_TYPES:
                raise UnsupportedInstrumentError(
                    f"{symbol} resolved as non-equity instrument type '{instrument_type}', "
                    "which is not supported by this equity-only research model. "
                    "Instruments are never substituted."
                )

        if prices is None or not isinstance(prices, pd.DataFrame) or prices.empty:
            raise SymbolNotFoundError(
                f"No daily price data was returned by Yahoo Finance for '{symbol}'. "
                "Check that the ticker symbol is spelled accurately and includes any "
                "exchange suffix (such as .NS)."
            )

        from .sessions import tag
        return tag(prices, symbol, metadata or {})
