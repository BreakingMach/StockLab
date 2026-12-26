from datetime import datetime, timezone
from types import SimpleNamespace
from app import research
from app.config import FEATURE_COLUMNS
from app.news import EquityHeadlines, NewsService


def test_calibration():
    result = research.estimate([SimpleNamespace(name=k,value=0.) for k in FEATURE_COLUMNS])
    assert 0 < result["up"] < 1
    assert float(result["up_label"][:-1])+float(result["flat_or_down_label"][:-1]) == 100
    assert result["evaluation"]["rows"][-1] == 4930


def test_spot_rejects_wrong_asset(monkeypatch):
    monkeypatch.setattr(research,"_quote",None)
    monkeypatch.setattr(research,"_retry",0)
    data = dict(price=32.1, symbol="XAU",currency="USD",updatedAt=datetime.now(timezone.utc).isoformat())
    monkeypatch.setattr(research.requests,"get",lambda *a,**k: SimpleNamespace(raise_for_status=lambda:None,json=lambda:data))
    assert research.silver()["status"] == "unavailable"
    research._retry=0
    data["symbol"]="XAG"
    assert research.silver()["price"] == 32.1


def test_yahoo_filter(monkeypatch):
    from unittest.mock import MagicMock
    feed=MagicMock()
    feed.__enter__.return_value=feed
    stamp=datetime.now(timezone.utc).isoformat()
    feed.raw.read.return_value=("<rss><channel>"+"".join(
        f"<item><title>{title}</title><pubDate>{stamp}</pubDate><link>https://finance.yahoo.com/story</link></item>"
        for title in ["Nvidia profits rise","Unrelated markets"])+"</channel></rss>").encode()
    monkeypatch.setattr(research.requests,"get",lambda *a,**k:feed)
    news=NewsService(fetcher=EquityHeadlines()).get_symbol_news("NVDA")
    assert len(news.items)==1 and news.items[0].title=="Nvidia profits rise"
    assert news.source_name=="Yahoo Finance"

def test_market_calibration():
    features=[SimpleNamespace(name=k,value=0.) for k in FEATURE_COLUMNS]
    india=research.estimate(features,"MCX.NS")
    assert india["market"]=="India" and india["evaluation"]["symbol"]["n"]==490
    assert research.estimate(features,"TCS.BO")["up"]==india["up"]
    assert research.estimate(features,"MSFT")["up"]!=india["up"]
    assert research.audit_report()["brier_diff_95"][0]<0<research.audit_report()["brier_diff_95"][1]


def test_india_news(monkeypatch):
    from unittest.mock import MagicMock
    from app.sentiment import score_headline_sentiment
    feed=MagicMock()
    feed.__enter__.return_value=feed
    stamp=datetime.now(timezone.utc).isoformat()
    feed.raw.read.return_value=("<rss><channel>"+"".join(
        f"<item><title>{title}</title><pubDate>{stamp}</pubDate><link>https://news.google.com/rss/articles/test</link></item>"
        for title in ["MCX shares hit upper circuit","MCX shares hit upper circuit","Silver futures hit record on MCX"])+"</channel></rss>").encode()
    monkeypatch.setattr(research.requests,"get",lambda *a,**k:feed)
    news=NewsService(fetcher=EquityHeadlines()).get_symbol_news("MCX.NS")
    assert len(news.items)==1 and news.positive_count==1
    assert "India" in news.source_name
    assert score_headline_sentiment("Shares hit lower circuit").label=="negative"
