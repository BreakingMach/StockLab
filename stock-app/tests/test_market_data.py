"""Symbol validation, non-substitution policy, and yfinance adapter error tests."""

from __future__ import annotations

import builtins
import sys
import types

import pandas as pd
import pytest

from app.errors import (
    DataProviderError,
    DataProviderUnavailableError,
    InvalidSymbolError,
    SymbolNotFoundError,
    UnsupportedInstrumentError,
)
from app.market_data import YFinanceHistoryFetcher, validate_equity_symbol


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("aapl", "AAPL"),
        ("  MSFT  ", "MSFT"),
        ("infy.ns", "INFY.NS"),
        ("BRK-B", "BRK-B"),
        ("0700.HK", "0700.HK"),
        ("HINDCOPPER.NS", "HINDCOPPER.NS"),
    ],
)
def test_valid_equity_tickers_normalized(raw: str, expected: str) -> None:
    assert validate_equity_symbol(raw) == expected


@pytest.mark.parametrize(
    "bad",
    [
        "XAGUSD",
        "xagusd",
        "XAG/USD",
        "XAGUSD=X",
        "XAUUSD",
        "XAGINR",
        "XAUEUR",
        "EURCHF",
        "SGDINR",
        "EURUSD=X",
        "USDINR=X",
        "SI=F",
        "GC=F",
        "^GSPC",
        "^NSEI",
        "BTC-USD",
        "ETH-EUR",
    ],
)
def test_unsupported_instruments_rejected_without_substitution(bad: str) -> None:
    with pytest.raises(UnsupportedInstrumentError) as exc_info:
        validate_equity_symbol(bad)
    msg = exc_info.value.message.lower()
    assert "never substitutes" in msg
    if "XAGUSD" in bad.upper():
        assert "unavailable from the tested yahoo endpoint" in msg


@pytest.mark.parametrize(
    "invalid",
    [
        "",
        "   ",
        "AAPL$",
        "TWO WORDS",
        "<script>alert(1)</script>",
        "AAPL..NS",
        "BRK--B",
        ".AAPL",
        "AAPL.",
        "A" * 25,
    ],
)
def test_invalid_symbol_formats_rejected(invalid: str) -> None:
    with pytest.raises(InvalidSymbolError):
        validate_equity_symbol(invalid)


def test_yfinance_fetcher_calls_auto_adjust_true(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str, bool]] = []
    dates = pd.bdate_range("2026-10-01", periods=30, tz="America/New_York")
    sample_df = pd.DataFrame({"Close": [100.0 + i for i in range(30)]}, index=dates)

    class FakeTicker:
        def __init__(self, symbol: str) -> None:
            self.symbol = symbol
            self.history_metadata = {"instrumentType": "EQUITY","currency":"USD","exchangeTimezoneName":"America/New_York"}

        def history(self, *, period: str, auto_adjust: bool, timeout: int) -> pd.DataFrame:
            calls.append((self.symbol, period, auto_adjust))
            return sample_df

    fake_yf = types.SimpleNamespace(Ticker=FakeTicker)
    monkeypatch.setitem(sys.modules, "yfinance", fake_yf)

    fetcher = YFinanceHistoryFetcher()
    df = fetcher.fetch_daily_history("AAPL", period="6mo")
    assert len(df) == 30
    assert calls == [("AAPL", "6mo", True)]


def test_yfinance_fetcher_empty_non_equity_and_exception_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class EmptyTicker:
        def __init__(self, symbol: str) -> None:
            self.history_metadata = {}

        def history(self, *, period: str, auto_adjust: bool, timeout: int) -> pd.DataFrame:
            return pd.DataFrame()

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=EmptyTicker))
    fetcher = YFinanceHistoryFetcher()
    with pytest.raises(SymbolNotFoundError):
        fetcher.fetch_daily_history("UNKNOWNXYZ")

    class CurrencyTicker:
        def __init__(self, symbol: str) -> None:
            self.history_metadata = {"instrumentType": "CURRENCY"}

        def history(self, *, period: str, auto_adjust: bool, timeout: int) -> pd.DataFrame:
            dates = pd.bdate_range("2026-10-01", periods=25, tz="UTC")
            return pd.DataFrame({"Close": [1.1] * 25}, index=dates)

    monkeypatch.setitem(
        sys.modules, "yfinance", types.SimpleNamespace(Ticker=CurrencyTicker)
    )
    with pytest.raises(UnsupportedInstrumentError):
        fetcher.fetch_daily_history("SOMECURR")

    class BrokenTicker:
        def __init__(self, symbol: str) -> None:
            pass

        def history(self, *, period: str, auto_adjust: bool, timeout: int) -> pd.DataFrame:
            raise RuntimeError("Yahoo timeout")

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=BrokenTicker))
    with pytest.raises(DataProviderError):
        fetcher.fetch_daily_history("AAPL")


def test_yfinance_missing_raises_provider_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_import = builtins.__import__

    def fake_import(name: str, *args, **kwargs):
        if name == "yfinance":
            raise ImportError("No module named 'yfinance'")
        return real_import(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "yfinance", raising=False)
    monkeypatch.setattr(builtins, "__import__", fake_import)

    fetcher = YFinanceHistoryFetcher()
    with pytest.raises(DataProviderUnavailableError):
        fetcher.fetch_daily_history("AAPL")
