import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from app.sessions import sessions, validate_window
from app.price_forecast import build_price_features, PriceForecastModel, PRICE_FEATURES
from app.errors import InsufficientDataError, StaleDataError, DataProviderError
from app.main import create_app
from app.market_data import YFinanceHistoryFetcher


def test_early_close_and_holidays():
    for ticker, now, expected in [
        ("AAPL","2025-11-28 17:59","2025-11-26"),
        ("NVDA","2025-11-28 18:01","2025-11-28"),
        ("TCS.BO","2026-12-25 14:00","2026-12-24"),
        ("INFY.NS","2027-01-26 15:00","2027-01-25"),
        ("RELIANCE.NS","2027-01-27 10:01","2027-01-27"),
    ]:
        latest, following = sessions(ticker,pd.Timestamp(now,tz="UTC"))
        assert str(latest)==expected and following>latest


def bars():
    c = 100+np.sin(np.arange(300))
    return pd.DataFrame(dict(Open=c,High=c+1,Low=c-1,Close=c,Volume=1000),
                        index=pd.bdate_range("2024-01-01",periods=len(c)))


def test_prefix_parity():
    data = bars()
    prefix = data.iloc[:-1]
    model = PriceForecastModel()
    row = build_price_features(data,"US").iloc[-2]
    result = model.predict(prefix,"AAPL",as_of=data.index[-1])
    assert result["features"]==pytest.approx(row[list(PRICE_FEATURES)].to_dict())
    data.iloc[-1] *= 100
    assert model.predict(data,"AAPL",as_of=data.index[-1])["features"]==result["features"]


def test_stale_or_invalid():
    data = bars()
    data.attrs["latest"]="2028-01-01"
    with pytest.raises(StaleDataError):
        validate_window(data)
    data.attrs["latest"]=str(data.index[-1].date())
    data.iloc[-1,0]=np.nan
    with pytest.raises(InsufficientDataError):
        validate_window(data)


def test_cached_history_expiry(monkeypatch):
    calls = []
    def history(self,symbol,*,period):
        calls.append(symbol)
        return bars()
    monkeypatch.setattr(YFinanceHistoryFetcher,"fetch_daily_history",history)
    import time
    now = [time.monotonic()]
    monkeypatch.setattr(time,"monotonic",lambda:now[0])
    app = create_app()
    fetch = app.state.service.fetcher
    fetch.fetch_daily_history("AAPL",period="2y")
    fetch.fetch_daily_history("AAPL",period="2y")
    now[0]+=61
    fetch.fetch_daily_history("AAPL",period="2y")
    assert calls==["AAPL","AAPL"]


def test_provider_failure(monkeypatch):
    def down(*args,**kwargs):
        raise DataProviderError("Offline")
    monkeypatch.setattr(YFinanceHistoryFetcher,"_yahoo",down)
    monkeypatch.setenv("TIINGO_TOKEN","testing")
    monkeypatch.setattr(YFinanceHistoryFetcher,"_tiingo",lambda *args:bars())
    assert len(YFinanceHistoryFetcher().fetch_daily_history("NVDA"))==300
    with pytest.raises(DataProviderError):
        YFinanceHistoryFetcher().fetch_daily_history("TCS.BO")


def test_news_outage_does_not_suppress_price(monkeypatch):
    app = create_app()
    def down(*args,**kwargs):
        raise RuntimeError("offline")
    data = bars()
    data.index = pd.bdate_range(end=pd.Timestamp.now().normalize()-pd.Timedelta(days=1), periods=len(data))
    monkeypatch.setattr(app.state.service.news_service,"get_symbol_news",down)
    monkeypatch.setattr(app.state.service.fetcher,"fetch_daily_history",lambda *a,**kw:data)
    payload = TestClient(app).get("/api/price-forecast?symbol=AAPL").json()
    assert payload["forecast"] and payload["news"] is None
