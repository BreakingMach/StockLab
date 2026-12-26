"""News headline retrieval (unconfigured by default; opt-in GDELT DOC 2.0), sanitization, and relevance."""

from __future__ import annotations

import html
import json
import os
import re
import threading
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Callable, Protocol
from urllib.parse import urlencode, urlsplit

import requests

from app.sentiment import (
    SENTIMENT_METHOD_DESCRIPTION,
    build_tentative_relevance_note,
    score_headline_sentiment,
)

ALLOWED_NEWS_HOSTS: frozenset[str] = frozenset({"api.gdeltproject.org"})
GDELT_DOC_BASE_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_CITATION_TEXT = "Data index courtesy of The GDELT Project (https://www.gdeltproject.org/)."
GDELT_TERMS_URL = "https://www.gdeltproject.org/about.html#termsofuse"
MAX_NEWS_BYTES = 512 * 1024  # 512 KiB strict cap
MAX_NEWS_ITEMS = 12
NEWS_TIMEOUT: tuple[float, float] = (3.0, 5.0)
NEWS_STALE_DAYS = 7
GDELT_MIN_INTERVAL_SECONDS = 5.2
GDELT_CACHE_TTL_SECONDS = 300.0
GDELT_CACHE_MAX_ENTRIES = 64

_KNOWN_COMPANY_QUERIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "AAPL": ('("Apple" OR AAPL) sourcelang:english', ("apple",)),
    "MSFT": ('("Microsoft" OR MSFT) sourcelang:english', ("microsoft",)),
    "JPM": ('("JPMorgan" OR "JP Morgan" OR JPM) sourcelang:english', ("jpmorgan", "jp morgan", "chase")),
    "INFY": ('("Infosys" OR INFY) sourcelang:english', ("infosys",)),
    "RELIANCE": ('("Reliance Industries" OR RELIANCE) sourcelang:english', ("reliance",)),
    "HINDCOPPER": (
        '("Hindustan Copper" OR HINDCOPPER) sourcelang:english',
        ("hindustan copper", "hindcopper"),
    ),
    "GOOGL": ('("Alphabet" OR "Google" OR GOOGL) sourcelang:english', ("alphabet", "google")),
    "GOOG": ('("Alphabet" OR "Google" OR GOOG) sourcelang:english', ("alphabet", "google")),
    "AMZN": ('("Amazon" OR AMZN) sourcelang:english', ("amazon",)),
    "META": ('("Meta Platforms" OR META) sourcelang:english', ("meta platforms", "facebook")),
    "NVDA": ('("Nvidia" OR NVDA) sourcelang:english', ("nvidia",)),
    "TSLA": ('("Tesla" OR TSLA) sourcelang:english', ("tesla",)),
}

_AMBIGUOUS_BASE_TICKERS: frozenset[str] = frozenset(
    {
        "AI",
        "ALL",
        "ARE",
        "BIG",
        "CAN",
        "CAR",
        "CASH",
        "CAT",
        "COST",
        "DO",
        "FAST",
        "FOR",
        "FUN",
        "GO",
        "GOOD",
        "HAS",
        "IT",
        "LOVE",
        "MAN",
        "NOW",
        "OLD",
        "ON",
        "ONE",
        "OPEN",
        "OUT",
        "PLAY",
        "REAL",
        "RUN",
        "SAVE",
        "SEE",
        "SO",
        "TRUE",
        "TWO",
        "UP",
        "WAY",
        "WELL",
        "WIN",
        "WORK",
    }
)


class _PlainTextExtractor(HTMLParser):
    """Strip all HTML markup cleanly to plain text without executing anything."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(html.unescape(f"&{name};"))

    def handle_charref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(html.unescape(f"&#{name};"))

    def get_text(self) -> str:
        raw = " ".join(self._chunks)
        return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def sanitize_untrusted_text(raw_text: str | None, *, max_len: int = 240) -> str:
    """Strip HTML tags/scripts and collapse whitespace from untrusted feed strings."""
    if not raw_text:
        return ""
    parser = _PlainTextExtractor()
    parser.feed(str(raw_text))
    parser.close()
    cleaned = parser.get_text()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def sanitize_external_url(raw_url: str | None) -> str | None:
    """Allow only absolute http(s) URLs with a non-empty host; reject script/data URIs."""
    if not raw_url:
        return None
    candidate = str(raw_url).strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return None
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"}:
        return None
    if not parsed.netloc:
        return None
    return candidate


def is_ambiguous_symbol(symbol: str) -> bool:
    """Return True if ticker is very short or collides with common English words."""
    base = symbol.split(".", 1)[0].upper()
    return len(base) <= 2 or base in _AMBIGUOUS_BASE_TICKERS


def build_gdelt_doc_url(symbol: str) -> str:
    """Build fixed-host GDELT DOC 2.0 artlist JSON query for a validated equity ticker."""
    base = symbol.split(".", 1)[0].upper()
    if base in _KNOWN_COMPANY_QUERIES:
        query_expr = _KNOWN_COMPANY_QUERIES[base][0]
    else:
        if len(base) < 3 or is_ambiguous_symbol(symbol):
            raise NewsFetchError(
                "ambiguous_unconfigured",
                f"Ticker '{symbol}' is too short or ambiguous for unmapped GDELT keyword search.",
            )
        query_expr = f'"{base}" sourcelang:english'

    params = urlencode(
        {
            "query": query_expr,
            "mode": "artlist",
            "maxrecords": str(MAX_NEWS_ITEMS),
            "format": "json",
            "sort": "datedesc",
            "timespan": "7d",
        }
    )
    url = f"{GDELT_DOC_BASE_URL}?{params}"
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_NEWS_HOSTS:
        raise NewsFetchError("error", "Disallowed news host.")
    return url


def _parse_seen_date(raw_date: str | None, *, now_utc: datetime) -> tuple[str | None, int | None]:
    """Parse GDELT seendate (YYYYMMDDTHHMMSSZ) or ISO/RFC timestamp; ignore future dates."""
    if not raw_date:
        return None, None
    text = raw_date.strip()
    dt: datetime | None = None
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            dt = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
            break
        except ValueError:
            continue
    if dt is None:
        try:
            dt = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            try:
                dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                return None, None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)

    if (dt - now_utc).total_seconds() > 300:
        return None, None

    age_days = max(0, (now_utc.date() - dt.date()).days)
    return dt.strftime("%Y-%m-%d %H:%M UTC"), age_days


def _classify_relevance(symbol: str, title: str, summary: str = "") -> str:
    """Classify whether headline directly mentions the symbol or mapped company."""
    haystack = f"{title} {summary}".lower()
    base = symbol.split(".", 1)[0].lower()
    full_sym = symbol.lower()

    if re.search(rf"(?<![a-z0-9]){re.escape(full_sym)}(?![a-z0-9])", haystack):
        return "direct"
    if len(base) >= 3 and re.search(rf"(?<![a-z0-9]){re.escape(base)}(?![a-z0-9])", haystack):
        return "direct"
    if f"${base}" in haystack or f"({base})" in haystack or f":{base}" in haystack:
        return "direct"
    aliases = _KNOWN_COMPANY_QUERIES.get(symbol.split(".", 1)[0].upper(), ("", ()))[1]
    for alias in aliases:
        if alias in haystack:
            return "direct"
    return "feed_associated"


@dataclass(frozen=True)
class NewsHeadlineItem:
    """Sanitized single headline item with transparent sentiment metadata."""

    title: str
    url: str | None
    publisher: str
    published_at: str | None
    age_days: int | None
    relevance: str
    sentiment_label: str
    sentiment_score: float
    positive_terms: tuple[str, ...]
    negative_terms: tuple[str, ...]
    negated_terms: tuple[str, ...]


@dataclass(frozen=True)
class NewsPanelResult:
    """Complete news sentiment & relevance summary returned for an equity query."""

    symbol: str
    status: str  # "ok", "unconfigured", "empty", "stale", "rate_limited", "unavailable", "error"
    source_name: str
    source_url: str
    citation_text: str
    status_note: str
    is_ambiguous_symbol: bool
    is_stale: bool
    overall_tone: str
    mean_sentiment_score: float
    positive_count: int
    neutral_count: int
    negative_count: int
    direct_relevance_count: int
    method_description: str
    tentative_relevance_note: str
    items: tuple[NewsHeadlineItem, ...]

    def to_api_dict(self) -> dict[str, object]:
        """Serialize news panel result to JSON-safe dict."""
        return {
            "symbol": self.symbol,
            "status": self.status,
            "source_name": self.source_name,
            "source_url": self.source_url,
            "citation_text": self.citation_text,
            "status_note": self.status_note,
            "is_ambiguous_symbol": self.is_ambiguous_symbol,
            "is_stale": self.is_stale,
            "overall_tone": self.overall_tone,
            "mean_sentiment_score": self.mean_sentiment_score,
            "positive_count": self.positive_count,
            "neutral_count": self.neutral_count,
            "negative_count": self.negative_count,
            "direct_relevance_count": self.direct_relevance_count,
            "method_description": self.method_description,
            "tentative_relevance_note": self.tentative_relevance_note,
            "items": [asdict(item) for item in self.items],
        }


class NewsFetcher(Protocol):
    """Protocol for retrieving raw headline payloads (JSON bytes) for an equity symbol."""

    def fetch_news_payload(self, symbol: str) -> tuple[str, bytes]:
        """Return (source_url, raw_json_bytes) or raise a NewsFetchError."""


class NewsFetchError(Exception):
    """Typed non-fatal error for news retrieval failures or unconfigured state."""

    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class UnconfiguredNewsFetcher:
    """Default safe no-network news stub until a permitted live provider is verified."""

    def fetch_news_payload(self, symbol: str) -> tuple[str, bytes]:
        raise NewsFetchError(
            "unconfigured",
            "Live news fetching is unconfigured by default. Google News RSS permits personal "
            "non-commercial feed readers only; Yahoo Finance RSS lacks verified public app "
            "redistribution permission; and a GDELT DOC 2.0 browser probe returned a 1 request "
            "per 5 seconds rate-limit notice rather than verified JSON results (live access "
            "unverified). Opt-in evaluation (NEWS_PROVIDER=gdelt) enforces a 5s cooldown and cache.",
        )


class GdeltDocNewsFetcher:
    """Opt-in GDELT DOC 2.0 artlist JSON fetcher (fixed host, redirects off, bounded size)."""

    def fetch_news_payload(self, symbol: str) -> tuple[str, bytes]:
        url = build_gdelt_doc_url(symbol)
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED_NEWS_HOSTS:
            raise NewsFetchError("error", "Blocked disallowed news feed host.")

        try:
            resp = requests.get(
                url,
                headers={"User-Agent": "StockLab-Research/1.0 (+local-research)"},
                timeout=NEWS_TIMEOUT,
                allow_redirects=False,
                stream=True,
            )
        except requests.Timeout as exc:
            raise NewsFetchError(
                "unavailable", "GDELT DOC 2.0 request timed out."
            ) from exc
        except requests.RequestException as exc:
            raise NewsFetchError(
                "unavailable",
                f"GDELT DOC 2.0 endpoint could not be reached ({type(exc).__name__}).",
            ) from exc

        try:
            if resp.status_code == 429:
                raise NewsFetchError(
                    "rate_limited",
                    "GDELT DOC 2.0 returned HTTP 429 (limit: 1 request per 5 seconds).",
                )
            if 300 <= resp.status_code < 400:
                raise NewsFetchError(
                    "unavailable",
                    f"GDELT DOC 2.0 returned redirect HTTP {resp.status_code}; blocked by host policy.",
                )
            if resp.status_code >= 400:
                raise NewsFetchError(
                    "error",
                    f"GDELT DOC 2.0 returned HTTP {resp.status_code}.",
                )

            chunks: list[bytes] = []
            total = 0
            for chunk in resp.iter_content(chunk_size=16384):
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_NEWS_BYTES:
                    raise NewsFetchError(
                        "error",
                        f"GDELT payload exceeded the {MAX_NEWS_BYTES // 1024} KiB limit and was aborted.",
                    )
                chunks.append(chunk)
            return url, b"".join(chunks)
        finally:
            resp.close()


def parse_gdelt_articles(
    raw_json: bytes,
    *,
    symbol: str,
    now_utc: datetime | None = None,
) -> list[NewsHeadlineItem]:
    """Parse GDELT DOC 2.0 artlist JSON safely without executing or fetching article bodies."""
    if not raw_json or len(raw_json) > MAX_NEWS_BYTES:
        raise NewsFetchError("error", "Empty or oversized GDELT response payload.")

    text = raw_json.decode("utf-8", errors="replace").strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        lower = text.lower()
        if (
            "limit requests" in lower
            or "every 5 seconds" in lower
            or "too many" in lower
            or "rate" in lower
        ):
            raise NewsFetchError(
                "rate_limited",
                "GDELT DOC 2.0 throttled the query (1 request every 5 seconds limit).",
            ) from exc
        raise NewsFetchError(
            "error",
            "GDELT DOC 2.0 returned non-JSON or malformed output.",
        ) from exc

    if not isinstance(payload, dict):
        raise NewsFetchError("error", "Unexpected GDELT DOC 2.0 payload structure.")

    raw_articles = payload.get("articles", [])
    if not isinstance(raw_articles, list):
        raise NewsFetchError("error", "GDELT payload missing 'articles' list.")

    reference_now = now_utc or datetime.now(timezone.utc)
    items: list[NewsHeadlineItem] = []

    for art in raw_articles[:MAX_NEWS_ITEMS]:
        if not isinstance(art, dict):
            continue
        title = sanitize_untrusted_text(art.get("title"), max_len=240)
        if not title:
            continue
        publisher = sanitize_untrusted_text(art.get("domain"), max_len=80) or "Unknown domain"
        safe_url = sanitize_external_url(art.get("url"))
        pub_str, age_days = _parse_seen_date(art.get("seendate"), now_utc=reference_now)

        relevance = _classify_relevance(symbol, title)
        sent = score_headline_sentiment(title)
        items.append(
            NewsHeadlineItem(
                title=title,
                url=safe_url,
                publisher=publisher,
                published_at=pub_str,
                age_days=age_days,
                relevance=relevance,
                sentiment_label=sent.label,
                sentiment_score=sent.score,
                positive_terms=sent.positive_terms,
                negative_terms=sent.negative_terms,
                negated_terms=sent.negated_terms,
            )
        )

    return items


def get_default_news_fetcher() -> NewsFetcher:
    """Return configured news fetcher; defaults to unconfigured unless opted into gdelt."""
    provider = os.environ.get("NEWS_PROVIDER", "").strip().lower()
    if provider == "gdelt":
        return GdeltDocNewsFetcher()
    return UnconfiguredNewsFetcher()


class NewsService:
    """Coordinates news retrieval, TTL caching, 5s cooldown throttling, and sentiment notes."""

    def __init__(
        self,
        *,
        fetcher: NewsFetcher | None = None,
        cache_ttl_seconds: float = GDELT_CACHE_TTL_SECONDS,
        min_request_interval_seconds: float = GDELT_MIN_INTERVAL_SECONDS,
        monotonic_fn: Callable[[], float] | None = None,
    ) -> None:
        self.fetcher = fetcher or get_default_news_fetcher()
        self.cache_ttl_seconds = cache_ttl_seconds
        self.min_request_interval_seconds = min_request_interval_seconds
        self._monotonic = monotonic_fn or time.monotonic
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, tuple[float, NewsPanelResult]] = OrderedDict()
        self._last_upstream_attempt: float | None = None

    def _error_result(
        self,
        *,
        symbol: str,
        status: str,
        source_name: str,
        source_url: str,
        message: str,
        ambiguous: bool,
    ) -> NewsPanelResult:
        tone, note = build_tentative_relevance_note(
            symbol=symbol,
            positive_count=0,
            neutral_count=0,
            negative_count=0,
            mean_score=0.0,
            direct_count=0,
            total_count=0,
            is_ambiguous=ambiguous,
            is_stale=False,
        )
        return NewsPanelResult(
            symbol=symbol,
            status=status,
            source_name=source_name,
            source_url=source_url,
            citation_text=GDELT_CITATION_TEXT,
            status_note=message,
            is_ambiguous_symbol=ambiguous,
            is_stale=False,
            overall_tone=tone,
            mean_sentiment_score=0.0,
            positive_count=0,
            neutral_count=0,
            negative_count=0,
            direct_relevance_count=0,
            method_description=SENTIMENT_METHOD_DESCRIPTION,
            tentative_relevance_note=note,
            items=(),
        )

    def get_symbol_news(
        self, symbol: str, *, now_utc: datetime | None = None
    ) -> NewsPanelResult:
        """Fetch and analyze headlines with TTL caching and non-blocking 5s throttling."""
        ambiguous = is_ambiguous_symbol(symbol)
        source_name = "GDELT DOC 2.0 (Metadata Index)"
        source_url = GDELT_TERMS_URL

        if isinstance(self.fetcher, UnconfiguredNewsFetcher):
            try:
                self.fetcher.fetch_news_payload(symbol)
            except NewsFetchError as exc:
                return self._error_result(
                    symbol=symbol,
                    status=exc.status,
                    source_name="News Unconfigured (Policy Guard)",
                    source_url=source_url,
                    message=exc.message,
                    ambiguous=ambiguous,
                )

        now_mono = self._monotonic()
        with self._lock:
            cached = self._cache.get(symbol)
            if cached is not None:
                cached_at, cached_res = cached
                if (now_mono - cached_at) <= self.cache_ttl_seconds:
                    self._cache.move_to_end(symbol)
                    return NewsPanelResult(
                        symbol=cached_res.symbol,
                        status=cached_res.status,
                        source_name=cached_res.source_name,
                        source_url=cached_res.source_url,
                        citation_text=cached_res.citation_text,
                        status_note=f"{cached_res.status_note} (Served from local TTL cache.)",
                        is_ambiguous_symbol=cached_res.is_ambiguous_symbol,
                        is_stale=cached_res.is_stale,
                        overall_tone=cached_res.overall_tone,
                        mean_sentiment_score=cached_res.mean_sentiment_score,
                        positive_count=cached_res.positive_count,
                        neutral_count=cached_res.neutral_count,
                        negative_count=cached_res.negative_count,
                        direct_relevance_count=cached_res.direct_relevance_count,
                        method_description=cached_res.method_description,
                        tentative_relevance_note=cached_res.tentative_relevance_note,
                        items=cached_res.items,
                    )
                del self._cache[symbol]

            if (
                self._last_upstream_attempt is not None
                and (now_mono - self._last_upstream_attempt) < self.min_request_interval_seconds
            ):
                wait_rem = max(
                    0.1,
                    self.min_request_interval_seconds - (now_mono - self._last_upstream_attempt),
                )
                return self._error_result(
                    symbol=symbol,
                    status="rate_limited",
                    source_name=source_name,
                    source_url=source_url,
                    message=(
                        "GDELT DOC 2.0 enforces a 1-request-per-5-seconds limit; local cooldown "
                        f"active ({wait_rem:.1f}s remaining) to avoid hammering the endpoint."
                    ),
                    ambiguous=ambiguous,
                )

            self._last_upstream_attempt = now_mono

        try:
            source_url, raw_json = self.fetcher.fetch_news_payload(symbol)
            items = parse_gdelt_articles(raw_json, symbol=symbol, now_utc=now_utc)
        except NewsFetchError as exc:
            return self._error_result(
                symbol=symbol,
                status=exc.status,
                source_name=(
                    "News Unconfigured (Policy Guard)"
                    if exc.status == "unconfigured"
                    else source_name
                ),
                source_url=source_url,
                message=exc.message,
                ambiguous=ambiguous,
            )

        if not items:
            empty_res = self._error_result(
                symbol=symbol,
                status="empty",
                source_name=source_name,
                source_url=source_url,
                message=f"No matching headlines were returned by GDELT DOC 2.0 for {symbol}.",
                ambiguous=ambiguous,
            )
            with self._lock:
                self._cache[symbol] = (self._monotonic(), empty_res)
                if len(self._cache) > GDELT_CACHE_MAX_ENTRIES:
                    self._cache.popitem(last=False)
            return empty_res

        pos_count = sum(1 for i in items if i.sentiment_label == "positive")
        neu_count = sum(1 for i in items if i.sentiment_label == "neutral")
        neg_count = sum(1 for i in items if i.sentiment_label == "negative")
        mean_score = round(sum(i.sentiment_score for i in items) / len(items), 3)
        direct_count = sum(1 for i in items if i.relevance == "direct")
        ages = [i.age_days for i in items if i.age_days is not None]
        is_stale = bool(ages) and min(ages) > NEWS_STALE_DAYS
        status = "stale" if is_stale else "ok"

        status_note = (
            f"All retrieved headlines are older than {NEWS_STALE_DAYS} days."
            if is_stale
            else f"Parsed {len(items)} sanitized headline record(s) from GDELT DOC 2.0."
        )
        if ambiguous:
            status_note += (
                f" Note: '{symbol}' is short or overlaps with common words; verify relevance."
            )

        tone, note = build_tentative_relevance_note(
            symbol=symbol,
            positive_count=pos_count,
            neutral_count=neu_count,
            negative_count=neg_count,
            mean_score=mean_score,
            direct_count=direct_count,
            total_count=len(items),
            is_ambiguous=ambiguous,
            is_stale=is_stale,
        )

        result = NewsPanelResult(
            symbol=symbol,
            status=status,
            source_name=source_name,
            source_url=source_url,
            citation_text=GDELT_CITATION_TEXT,
            status_note=status_note,
            is_ambiguous_symbol=ambiguous,
            is_stale=is_stale,
            overall_tone=tone,
            mean_sentiment_score=mean_score,
            positive_count=pos_count,
            neutral_count=neu_count,
            negative_count=neg_count,
            direct_relevance_count=direct_count,
            method_description=SENTIMENT_METHOD_DESCRIPTION,
            tentative_relevance_note=note,
            items=tuple(items),
        )
        with self._lock:
            self._cache[symbol] = (self._monotonic(), result)
            if len(self._cache) > GDELT_CACHE_MAX_ENTRIES:
                self._cache.popitem(last=False)
        return result
