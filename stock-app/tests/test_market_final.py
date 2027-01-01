"""Final-session exchange report verification and cache semantics."""
import numpy as np
import pandas as pd
import pytest
from app import market_data
from app.main import create_app


@pytest.mark.parametrize("symbol,venue,exchange", [
    ("INFY.NS", "NSE", "NSI"), ("RELIANCE.NS", "NSE", "NSI"), ("TCS.BO", "BSE", "BSE")])
@pytest.mark.parametrize("case", ["ok", "stale", "wrong_exchange", "different_price", "split",
                                  "adjustment_mismatch", "gap", "duplicate", "offline", "wrong_ticker"])
def test_final_bar(monkeypatch, symbol, venue, exchange, case):
    data = pd.DataFrame({
        "Open":[101., np.nan], "High":[103., np.nan], "Low":[100., np.nan],
        "Close":[102., np.nan], "Volume":[450, 0], "Dividends":[0, 0],
        "Stock Splits":[0, int(case == "split")]},
        index=pd.to_datetime(["2026-12-29" if case == "gap" else "2026-12-30", "2026-12-31"]))
    data.attrs["latest"] = "2026-12-31"
    meta = dict(symbol=symbol, currency="INR", exchangeName="NYQ" if case=="wrong_exchange" else exchange,
                regularMarketTime="2026-12-30T15:31+05:30" if case=="stale" else "2026-12-31T15:31+05:30",
                regularMarketPrice=104 if case=="different_price" else 103,
                regularMarketDayHigh=105, regularMarketDayLow=99)

    def report(v, day):
        assert (v, day) == (venue, "2026-12-31")
        if case == "offline":
            raise TimeoutError()
        row = dict(TckrSymb="OTHER" if case=="wrong_ticker" else symbol[:-3],
                   OpnPric=102, HghPric=105, LwPric=99, ClsPric=103, TtlTradgVol=500,
                   PrvsClsgPric=100 if case=="adjustment_mismatch" else 102)
        return pd.DataFrame([row, row] if case=="duplicate" else [row])

    monkeypatch.setattr(market_data, "_final_bhavcopy", report)
    market_data._complete_indian_close(data, symbol, meta)
    assert data.Close.iloc[0] == 102
    if case == "ok":
        assert data.Close.iloc[-1] == 103 and data.Volume.iloc[-1] == 500
        assert data.attrs["final_exchange"] == venue
    else:
        assert np.isnan(data.Close.iloc[-1]) and "final_exchange" not in data.attrs


def test_refresh_replaces_only_one_snapshot(monkeypatch):
    calls = []

    def fetch(self, symbol, *, period):
        calls.append(symbol)
        return pd.DataFrame({"Close":[len(calls)]})

    monkeypatch.setattr(market_data.YFinanceHistoryFetcher, "fetch_daily_history", fetch)
    fetcher = create_app().state.service.fetcher
    for symbol in ["AAPL","NVDA"]:
        fetcher.fetch_daily_history(symbol, period="2y")
    fetcher.fetch_daily_history("NVDA", period="2y", refresh=True)
    assert fetcher.fetch_daily_history("AAPL", period="2y").Close.iloc[0] == 1
    assert fetcher.fetch_daily_history("NVDA", period="2y").Close.iloc[0] == 3
    assert calls == ["AAPL","NVDA","NVDA"]


def test_empty_news_retry_bypasses_cached_snapshot():
    from app.news import NewsService

    class EmptyFeed:
        calls = 0

        def fetch_news_payload(self, symbol):
            self.calls += 1
            return "https://example.org/", b'{"articles":[]}'

    feed = EmptyFeed()
    service = NewsService(fetcher=feed, min_request_interval_seconds=0)
    assert service.get_symbol_news("AAPL").status == "empty"
    service.get_symbol_news("AAPL")
    assert feed.calls == 1
    service.get_symbol_news("AAPL", refresh=True)
    assert feed.calls == 2
