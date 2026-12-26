from types import SimpleNamespace as N
from app.signal import decision
from app.main import app
from fastapi.testclient import TestClient


def test_votes():
    bars = [N(close=x) for x in range(1,30)]
    news = N(items=[N(relevance="direct",age_days=1,sentiment_score=1.)])
    assert decision(bars,.55,news)["label"]=="Buy"
    assert decision(bars[::-1],.45,news)["label"]=="Sell"
    news.items[0].age_days=8
    assert decision([bars[0]]*30,.5,news)["score"]==0


def test_method():
    page=TestClient(app).get("/model")
    assert page.status_code==200 and "Momentum" in page.text and "India" in page.text
