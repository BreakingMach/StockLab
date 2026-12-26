from app.symbols import equity_matches
from app.market_data import validate_equity_symbol


def test_equity_directory():
    quotes = [
        dict(symbol=s, exchange=e, quoteType=t)
        for s,e,t in [
            ("AAPL","NMS","EQUITY"), ("AAPL","NMS","EQUITY"),
            ("M&M.NS","NSI","EQUITY"), ("TCS.BO","BSE","EQUITY"),
            ("SPY","PCX","ETF"), ("VOD.L","LSE","EQUITY"),
        ]
    ]
    items = equity_matches(quotes)
    assert [i["exchange"] for i in items] == ["Nasdaq","NSE","BSE"]
    assert [validate_equity_symbol(i["symbol"]) for i in items] == ["AAPL","M&M.NS","TCS.BO"]
