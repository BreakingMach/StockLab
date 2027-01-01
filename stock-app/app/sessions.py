"""Exchange-local sessions. Supplement missing Indian holidays in PMC 5.1.3."""
from functools import lru_cache
import pandas as pd
import pandas_market_calendars as calendars
from app.errors import DataProviderError, InsufficientDataError, StaleDataError
import numpy as np

# NSE circulars 71777 and CMTR78111, plus Jan 2026 election closure.
CLOSED = set("""20260115 20260126 20260303 20260326 20260331 20260403 20260414
20260501 20260528 20260626 20260914 20261002 20261020 20261110 20261124 20261225
20270126 20270310 20270322 20270326 20270414 20270415 20270419 20270517 20270616 20271029""".split())

@lru_cache(maxsize=12)
def schedule(exchange, day):
    start = pd.Timestamp(day)
    table = calendars.get_calendar(exchange).schedule(start-pd.Timedelta(days=20),start+pd.Timedelta(days=20))
    if exchange != "NYSE":
        table = table[~table.index.strftime("%Y%m%d").isin(CLOSED)]
    return table.market_close

def sessions(symbol, now):
    exchange = "NSE" if symbol.endswith(".NS") else "BSE" if symbol.endswith(".BO") else "NYSE"
    closes = schedule(exchange, now.date())
    return closes[closes<=now].index[-1].date(), closes[closes>now].index[0].date()

def tag(prices, symbol, meta):
    india = symbol.endswith((".NS",".BO"))
    zone = "Asia/Kolkata" if india else "America/New_York"
    allowed = {zone, "Asia/Calcutta"} if india else {zone, "US/Eastern"}
    if (meta.get("currency") != ("INR" if india else "USD")
            or meta.get("exchangeTimezoneName") not in allowed
            or meta.get("symbol", symbol).upper() != symbol):
        raise DataProviderError("Provider identity, currency or time zone mismatch.")
    if prices.index.tz is not None:
        prices.index = prices.index.tz_convert(zone)
    prices.index = prices.index.normalize()
    if india:
        prices = prices.loc[~prices.index.strftime("%Y%m%d").isin(CLOSED)].copy()
    now = pd.Timestamp.now(tz="UTC")
    latest, following = sessions(symbol, now)
    prices.attrs.update(fetched_at=now.isoformat(), latest=str(latest), following=str(following),
                        company=meta.get("longName") or meta.get("shortName") or symbol)
    return prices

def validate_window(d):
    if str(d.index[-1].date()) != d.attrs["latest"]:
        raise StaleDataError("Awaiting the completed bar for "+d.attrs["latest"])
    w = d.tail(253)
    cols = ["Open","High","Low","Close","Volume"]
    if not set(cols).issubset(w):
        raise InsufficientDataError("Missing OHLCV fields.")
    a = w[cols].apply(pd.to_numeric,errors="coerce")
    invalid = ~np.isfinite(a.values).all(axis=1) | (a<=0).any(axis=1)
    if invalid.any():
        date = a.index[invalid][-1].date()
        valid = a.Close.where((a.Close > 0) & np.isfinite(a.Close)).dropna()
        last = str(valid.index[-1].date()) if len(valid) else "unavailable"
        raise InsufficientDataError(
            f"Daily prices or volume incomplete for {date}. Last valid close: {last}. "
            "Retry when the provider publishes a complete bar.")
    if ((a.High<a[["Open","Close"]].max(axis=1)).any()
        or (a.Low>a[["Open","Close"]].min(axis=1)).any()
        or ("Stock Splits" in w and not (w["Stock Splits"].between(0,1000)).all())
        or a.Close.pct_change(fill_method=None).abs().gt(.70).any()):
        raise InsufficientDataError("Invalid OHLCV or possible unadjusted corporate action.")
