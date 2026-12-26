"""Bounded Yahoo equity search. History and inference remain in PredictionService."""
from functools import lru_cache
import re

EXCHANGES = {"NMS":"Nasdaq","NGM":"Nasdaq","NCM":"Nasdaq","NYQ":"NYSE",
             "ASE":"NYSE American","PCX":"NYSE Arca","BTS":"Cboe",
             "PNK":"OTC","OQB":"OTC","OQX":"OTC","NSI":"NSE","BSE":"BSE"}


def equity_matches(quotes):
    found = {}
    for quote in quotes:
        symbol = quote.get("symbol", "")
        exchange = EXCHANGES.get(quote.get("exchange"))
        if quote.get("quoteType") != "EQUITY" or not exchange:
            continue
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9.&-]{0,19}", symbol):
            continue
        found[symbol] = dict(symbol=symbol, exchange=exchange,
                             name=quote.get("shortname") or quote.get("longname") or symbol)
    return list(found.values())[:12]


@lru_cache(maxsize=256)
def lookup(query):
    if len(query) < 2:
        return []
    import yfinance as yf
    return equity_matches(yf.Search(query, max_results=24, news_count=0, timeout=5).quotes)
