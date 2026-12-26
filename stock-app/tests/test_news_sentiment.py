"""Deterministic tests for GDELT DOC 2.0 opt-in news, policy guards, sanitization, and sentiment."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
import requests

from app.news import (
    ALLOWED_NEWS_HOSTS,
    GDELT_CITATION_TEXT,
    MAX_NEWS_BYTES,
    GdeltDocNewsFetcher,
    NewsFetchError,
    NewsService,
    build_gdelt_doc_url,
    is_ambiguous_symbol,
    parse_gdelt_articles,
    sanitize_external_url,
    sanitize_untrusted_text,
)
from app.sentiment import score_headline_sentiment


def _gdelt_json(articles: list[dict[str, object]]) -> bytes:
    return json.dumps({"articles": articles}).encode("utf-8")


class _StubNewsFetcher:
    def __init__(self, payload: bytes | NewsFetchError) -> None:
        self.payload = payload

    def fetch_news_payload(self, symbol: str) -> tuple[str, bytes]:
        if isinstance(self.payload, NewsFetchError):
            raise self.payload
        return build_gdelt_doc_url(symbol), self.payload


def test_default_news_service_is_unconfigured_with_no_network_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NEWS_PROVIDER", raising=False)

    def fail_if_called(*args, **kwargs):
        raise AssertionError("Default unconfigured NewsService must not perform network calls")

    monkeypatch.setattr(requests, "get", fail_if_called)

    res = NewsService().get_symbol_news("AAPL")
    assert res.status == "unconfigured"
    assert res.items == ()
    assert "google news rss" in res.status_note.lower()
    assert "yahoo finance rss" in res.status_note.lower()
    assert "gdelt" in res.status_note.lower()
    assert "5 seconds" in res.status_note.lower()


def test_gdelt_source_url_mapping_and_ambiguous_guard() -> None:
    us_url = build_gdelt_doc_url("AAPL")
    in_url = build_gdelt_doc_url("INFY.NS")
    assert us_url.startswith("https://api.gdeltproject.org/api/v2/doc/doc?")
    assert "mode=artlist" in us_url
    assert "format=json" in us_url
    assert "Apple" in us_url
    assert "Infosys" in in_url
    assert ALLOWED_NEWS_HOSTS == frozenset({"api.gdeltproject.org"})

    assert is_ambiguous_symbol("AI") is True
    assert is_ambiguous_symbol("AAPL") is False
    with pytest.raises(NewsFetchError) as exc_amb:
        build_gdelt_doc_url("AI")
    assert exc_amb.value.status == "ambiguous_unconfigured"


def test_gdelt_fetcher_handles_429_redirect_timeout_and_oversized_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResponse:
        def __init__(self, status_code: int, chunks: list[bytes]) -> None:
            self.status_code = status_code
            self._chunks = chunks
            self.closed = False

        def iter_content(self, chunk_size: int = 16384):
            return iter(self._chunks)

        def close(self) -> None:
            self.closed = True

    fetcher = GdeltDocNewsFetcher()

    monkeypatch.setattr(requests, "get", lambda *a, **kw: FakeResponse(429, [b""]))
    with pytest.raises(NewsFetchError) as exc_429:
        fetcher.fetch_news_payload("AAPL")
    assert exc_429.value.status == "rate_limited"

    monkeypatch.setattr(requests, "get", lambda *a, **kw: FakeResponse(302, [b""]))
    with pytest.raises(NewsFetchError) as exc_302:
        fetcher.fetch_news_payload("AAPL")
    assert exc_302.value.status == "unavailable"

    monkeypatch.setattr(
        requests,
        "get",
        lambda *a, **kw: FakeResponse(200, [b"x" * (MAX_NEWS_BYTES + 10)]),
    )
    with pytest.raises(NewsFetchError) as exc_big:
        fetcher.fetch_news_payload("AAPL")
    assert exc_big.value.status == "error"

    def raise_timeout(*a, **kw):
        raise requests.Timeout("timed out")

    monkeypatch.setattr(requests, "get", raise_timeout)
    with pytest.raises(NewsFetchError) as exc_to:
        fetcher.fetch_news_payload("AAPL")
    assert exc_to.value.status == "unavailable"


def test_sanitization_blocks_scripts_unsafe_urls_and_non_json_throttling() -> None:
    cleaned = sanitize_untrusted_text(
        '<script>alert(1)</script>Apple <b>beats</b> <img src=x onerror=alert(2)>'
    )
    assert cleaned == "Apple beats"
    assert sanitize_external_url("javascript:alert(1)") is None
    assert sanitize_external_url("data:text/html,<script>") is None
    assert sanitize_external_url("file:///c:/windows") is None
    ok_url = "https://www.reuters.com/technology/apple-earnings.html"
    assert sanitize_external_url(ok_url) == ok_url

    with pytest.raises(NewsFetchError) as exc_throttle:
        parse_gdelt_articles(b"Please limit requests to one every 5 seconds.", symbol="AAPL")
    assert exc_throttle.value.status == "rate_limited"
    assert "5 seconds" in exc_throttle.value.message

    with pytest.raises(NewsFetchError) as exc_bad_json:
        parse_gdelt_articles(b"<html>bad gateway</html>", symbol="AAPL")
    assert exc_bad_json.value.status == "error"

    now_utc = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    recent_seen = (now_utc - timedelta(hours=3)).strftime("%Y%m%dT%H%M%SZ")
    future_seen = (now_utc + timedelta(days=2)).strftime("%Y%m%dT%H%M%SZ")

    raw = _gdelt_json(
        [
            {
                "title": "<script>alert(9)</script>Apple beats estimates with strong growth",
                "url": "javascript:alert(1)",
                "seendate": recent_seen,
                "domain": "reuters.com",
            },
            {
                "title": "Future skewed headline",
                "url": "https://www.reuters.com/future.html",
                "seendate": future_seen,
                "domain": "reuters.com",
            },
        ]
    )
    items = parse_gdelt_articles(raw, symbol="AAPL", now_utc=now_utc)
    assert len(items) == 2
    assert "alert" not in items[0].title
    assert "<script>" not in items[0].title
    assert items[0].title == "Apple beats estimates with strong growth"
    assert items[0].url is None
    assert items[0].published_at == "2026-12-26 09:00 UTC"
    assert items[0].relevance == "direct"
    # Future timestamp must be suppressed rather than presented as valid future news.
    assert items[1].published_at is None
    assert items[1].age_days is None


def test_sentiment_lexicon_negation_clause_boundary_and_tentative_relevance() -> None:
    pos = score_headline_sentiment("Microsoft beats profit estimates on strong cloud growth")
    assert pos.label == "positive"
    assert pos.score >= 0.15
    assert "beats" in pos.positive_terms

    neg = score_headline_sentiment("Company faces lawsuit, recall warning, and sharp plunge")
    assert neg.label == "negative"
    assert neg.score <= -0.15
    assert "lawsuit" in neg.negative_terms

    # Clause break ("and") stops negation from flipping "misses".
    negated = score_headline_sentiment("Stock does not rally and misses growth target")
    assert "rally" in negated.negated_terms
    assert "misses" not in negated.negated_terms
    assert negated.label == "negative"

    neu = score_headline_sentiment("Company schedules quarterly earnings call for Tuesday")
    assert neu.label == "neutral"
    assert neu.score == 0.0


def test_news_service_ambiguity_staleness_empty_and_citation_states() -> None:
    now_utc = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    stale_seen = (now_utc - timedelta(days=14)).strftime("%Y%m%dT%H%M%SZ")
    recent_seen = (now_utc - timedelta(hours=5)).strftime("%Y%m%dT%H%M%SZ")

    class _AnySymbolStub:
        def __init__(self, payload: bytes) -> None:
            self.payload = payload

        def fetch_news_payload(self, symbol: str) -> tuple[str, bytes]:
            return "https://api.gdeltproject.org/api/v2/doc/doc?query=test", self.payload

    stale_raw = _gdelt_json(
        [
            {
                "title": "Broad market rally lifts tech shares",
                "url": "https://www.reuters.com/news/market.html",
                "seendate": stale_seen,
                "domain": "reuters.com",
            }
        ]
    )
    res_stale = NewsService(fetcher=_AnySymbolStub(stale_raw)).get_symbol_news(
        "AI", now_utc=now_utc
    )
    assert res_stale.status == "stale"
    assert res_stale.is_stale is True
    assert res_stale.is_ambiguous_symbol is True
    assert res_stale.direct_relevance_count == 0
    assert "not a causal claim or validated forecast" in res_stale.tentative_relevance_note.lower()
    assert "not an input to the 6-feature xgboost model" in res_stale.tentative_relevance_note.lower()

    empty_res = NewsService(fetcher=_StubNewsFetcher(_gdelt_json([]))).get_symbol_news(
        "AAPL", now_utc=now_utc
    )
    assert empty_res.status == "empty"
    assert empty_res.items == ()

    rl_res = NewsService(
        fetcher=_StubNewsFetcher(NewsFetchError("rate_limited", "HTTP 429 rate limited"))
    ).get_symbol_news("AAPL", now_utc=now_utc)
    assert rl_res.status == "rate_limited"
    assert "429" in rl_res.status_note

    ok_raw = _gdelt_json(
        [
            {
                "title": "Apple surges after record quarterly profit",
                "url": "https://www.reuters.com/apple-1.html",
                "seendate": recent_seen,
                "domain": "reuters.com",
            },
            {
                "title": "Apple announces new hardware partnership",
                "url": "https://www.cnbc.com/apple-2.html",
                "seendate": recent_seen,
                "domain": "cnbc.com",
            },
        ]
    )
    ok_res = NewsService(fetcher=_StubNewsFetcher(ok_raw)).get_symbol_news(
        "AAPL", now_utc=now_utc
    )
    assert ok_res.status == "ok"
    assert ok_res.citation_text == GDELT_CITATION_TEXT
    assert ok_res.overall_tone == "net positive"
    assert ok_res.positive_count == 2
    assert ok_res.direct_relevance_count == 2


def test_news_service_ttl_cache_and_5_second_cooldown_throttle() -> None:
    now_utc = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    recent_seen = (now_utc - timedelta(hours=2)).strftime("%Y%m%dT%H%M%SZ")
    clock = [100.0]
    calls: list[str] = []

    class _CountingFetcher:
        def fetch_news_payload(self, symbol: str) -> tuple[str, bytes]:
            calls.append(symbol)
            return (
                build_gdelt_doc_url(symbol),
                _gdelt_json(
                    [
                        {
                            "title": f"{symbol} beats earnings estimates",
                            "url": "https://www.reuters.com/sample.html",
                            "seendate": recent_seen,
                            "domain": "reuters.com",
                        }
                    ]
                ),
            )

    svc = NewsService(
        fetcher=_CountingFetcher(),
        cache_ttl_seconds=300.0,
        min_request_interval_seconds=5.2,
        monotonic_fn=lambda: clock[0],
    )

    first = svc.get_symbol_news("AAPL", now_utc=now_utc)
    assert first.status == "ok"
    assert calls == ["AAPL"]

    # Immediate repeat for AAPL within TTL hits local cache without calling upstream.
    clock[0] = 101.0
    cached = svc.get_symbol_news("AAPL", now_utc=now_utc)
    assert cached.status == "ok"
    assert "local ttl cache" in cached.status_note.lower()
    assert calls == ["AAPL"]

    # Requesting a different symbol (MSFT) within 5.2s triggers immediate cooldown throttle.
    clock[0] = 102.5
    throttled = svc.get_symbol_news("MSFT", now_utc=now_utc)
    assert throttled.status == "rate_limited"
    assert "5-seconds" in throttled.status_note.lower()
    assert calls == ["AAPL"]

    # After 5.2s elapses from initial attempt (100.0), MSFT proceeds cleanly.
    clock[0] = 106.0
    second = svc.get_symbol_news("MSFT", now_utc=now_utc)
    assert second.status == "ok"
    assert calls == ["AAPL", "MSFT"]

    # After TTL (300s) expires for AAPL, a fresh upstream call occurs.
    clock[0] = 407.0
    refreshed = svc.get_symbol_news("AAPL", now_utc=now_utc)
    assert refreshed.status == "ok"
    assert calls == ["AAPL", "MSFT", "AAPL"]
