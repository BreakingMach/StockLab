"""Transparent financial-headline lexicon sentiment scorer and tentative relevance helper."""

from __future__ import annotations

import re
from dataclasses import dataclass

_TOKEN_RE = re.compile(r"[a-z0-9']+|[,.;:!?]")
_CLAUSE_BREAKS: frozenset[str] = frozenset(
    {",", ".", ";", ":", "!", "?", "and", "but", "or", "yet", "while", "although", "though", "however"}
)

_POSITIVE_LEXICON: dict[str, float] = {
    "uppercircuit": 2.0, "multibagger": 1.5,
    "beat": 2.0,
    "beats": 2.0,
    "beating": 2.0,
    "surge": 2.0,
    "surges": 2.0,
    "surged": 2.0,
    "soar": 2.0,
    "soars": 2.0,
    "soared": 2.0,
    "upgrade": 2.0,
    "upgraded": 2.0,
    "upgrades": 2.0,
    "outperform": 2.0,
    "outperforms": 2.0,
    "bullish": 2.0,
    "record": 1.5,
    "rally": 1.5,
    "rallies": 1.5,
    "breakthrough": 1.5,
    "approval": 1.5,
    "approved": 1.5,
    "rise": 1.0,
    "rises": 1.0,
    "rose": 1.0,
    "rising": 1.0,
    "gain": 1.0,
    "gains": 1.0,
    "gained": 1.0,
    "strong": 1.0,
    "stronger": 1.0,
    "strength": 1.0,
    "higher": 1.0,
    "growth": 1.0,
    "grow": 1.0,
    "grows": 1.0,
    "profit": 1.0,
    "profits": 1.0,
    "profitable": 1.0,
    "rebound": 1.0,
    "rebounds": 1.0,
    "expand": 1.0,
    "expands": 1.0,
    "expansion": 1.0,
    "boost": 1.0,
    "boosts": 1.0,
    "boosted": 1.0,
    "dividend": 1.0,
    "buyback": 1.0,
    "partnership": 1.0,
    "contract": 1.0,
    "wins": 1.0,
    "won": 1.0,
    "optimistic": 1.0,
    "raise": 1.0,
    "raises": 1.0,
    "raised": 1.0,
}

_NEGATIVE_LEXICON: dict[str, float] = {
    "miss": -2.0,
    "lowercircuit": -2.0, "selloff": -1.5,
    "misses": -2.0,
    "missed": -2.0,
    "plunge": -2.0,
    "plunges": -2.0,
    "plunged": -2.0,
    "crash": -2.0,
    "crashes": -2.0,
    "crashed": -2.0,
    "downgrade": -2.0,
    "downgraded": -2.0,
    "downgrades": -2.0,
    "underperform": -2.0,
    "bearish": -2.0,
    "lawsuit": -2.0,
    "sued": -2.0,
    "fraud": -2.0,
    "investigation": -1.5,
    "probe": -1.5,
    "recall": -1.5,
    "default": -2.0,
    "bankruptcy": -2.0,
    "slump": -1.5,
    "slumps": -1.5,
    "slumped": -1.5,
    "tumble": -1.5,
    "tumbles": -1.5,
    "drop": -1.0,
    "drops": -1.0,
    "dropped": -1.0,
    "fall": -1.0,
    "falls": -1.0,
    "fell": -1.0,
    "falling": -1.0,
    "decline": -1.0,
    "declines": -1.0,
    "declined": -1.0,
    "cut": -1.0,
    "cuts": -1.0,
    "weak": -1.0,
    "weaker": -1.0,
    "weakness": -1.0,
    "lower": -1.0,
    "loss": -1.0,
    "losses": -1.0,
    "layoff": -1.0,
    "layoffs": -1.0,
    "delay": -1.0,
    "delays": -1.0,
    "delayed": -1.0,
    "risk": -1.0,
    "risks": -1.0,
    "warning": -1.5,
    "warns": -1.5,
    "warned": -1.5,
    "pressure": -1.0,
    "tariff": -1.0,
    "tariffs": -1.0,
    "fine": -1.0,
    "fined": -1.0,
    "penalty": -1.5,
    "concern": -1.0,
    "concerns": -1.0,
}

_NEGATION_TOKENS: frozenset[str] = frozenset(
    {
        "not",
        "no",
        "never",
        "without",
        "hardly",
        "barely",
        "neither",
        "nor",
        "cannot",
        "can't",
        "won't",
        "doesn't",
        "don't",
        "didn't",
        "isn't",
        "aren't",
        "avoids",
        "avoided",
        "fails",
        "failed",
    }
)

SENTIMENT_METHOD_DESCRIPTION = (
    "Transparent deterministic financial-headline lexicon with 3-token negation reversal "
    "(raw match sum normalized via raw / (|raw| + 2.5) into [-1.0, +1.0]; positive >= +0.15, "
    "negative <= -0.15). Headlines only — full articles are not fetched or executed."
)


@dataclass(frozen=True)
class HeadlineSentiment:
    """Per-headline sentiment breakdown for transparent display."""

    score: float
    label: str
    positive_terms: tuple[str, ...]
    negative_terms: tuple[str, ...]
    negated_terms: tuple[str, ...]


def score_headline_sentiment(headline: str) -> HeadlineSentiment:
    """Score a plain-text headline deterministically using an inspectable lexicon."""
    text = (headline or "").lower()
    text = re.sub(r"\b(upper|lower)[ -]circuit\b",r"\1circuit",text)
    tokens = _TOKEN_RE.findall(text)
    raw_sum = 0.0
    pos_hits: list[str] = []
    neg_hits: list[str] = []
    negated: list[str] = []

    for idx, tok in enumerate(tokens):
        weight = _POSITIVE_LEXICON.get(tok)
        if weight is None:
            weight = _NEGATIVE_LEXICON.get(tok)
        if weight is None:
            continue

        window_start = max(0, idx - 3)
        is_negated = False
        for j in range(idx - 1, window_start - 1, -1):
            if tokens[j] in _CLAUSE_BREAKS:
                break
            if tokens[j] in _NEGATION_TOKENS:
                is_negated = True
                break
        if is_negated:
            weight = -0.8 * weight
            negated.append(tok)

        raw_sum += weight
        if weight > 0:
            pos_hits.append(tok)
        else:
            neg_hits.append(tok)

    normalized = raw_sum / (abs(raw_sum) + 2.5) if raw_sum != 0.0 else 0.0
    normalized = round(max(-1.0, min(1.0, normalized)), 3)

    if normalized >= 0.15:
        label = "positive"
    elif normalized <= -0.15:
        label = "negative"
    else:
        label = "neutral"

    return HeadlineSentiment(
        score=normalized,
        label=label,
        positive_terms=tuple(dict.fromkeys(pos_hits)),
        negative_terms=tuple(dict.fromkeys(neg_hits)),
        negated_terms=tuple(dict.fromkeys(negated)),
    )


def build_tentative_relevance_note(
    *,
    symbol: str,
    positive_count: int,
    neutral_count: int,
    negative_count: int,
    mean_score: float,
    direct_count: int,
    total_count: int,
    is_ambiguous: bool,
    is_stale: bool,
) -> tuple[str, str]:
    """Return (overall_tone_label, tentative_directional_explanation)."""
    if total_count == 0:
        return (
            "no headlines",
            f"No recent public news headlines were retrieved for {symbol}, so news tone cannot be assessed.",
        )

    if mean_score >= 0.15 and positive_count > negative_count:
        overall_tone = "net positive"
        body = (
            f"Retrieved headlines for {symbol} lean positive ({positive_count} positive, "
            f"{neutral_count} neutral, {negative_count} negative; mean score {mean_score:+.2f}). "
            "Tentatively, favorable earnings, growth, or guidance headlines can coincide with "
            "constructive near-term sentiment, though equity prices often already discount known "
            "news or react oppositely to details in full reports and broader market moves."
        )
    elif mean_score <= -0.15 and negative_count > positive_count:
        overall_tone = "net negative"
        body = (
            f"Retrieved headlines for {symbol} lean negative ({positive_count} positive, "
            f"{neutral_count} neutral, {negative_count} negative; mean score {mean_score:+.2f}). "
            "Tentatively, negative legal, downgrade, or margin headlines can weigh on near-term "
            "investor sentiment, though stocks can also rebound if concerns were already priced in "
            "or offset by sector strength."
        )
    elif positive_count > 0 and negative_count > 0:
        overall_tone = "mixed"
        body = (
            f"Retrieved headlines for {symbol} show mixed tone ({positive_count} positive, "
            f"{neutral_count} neutral, {negative_count} negative; mean score {mean_score:+.2f}), "
            "suggesting competing narratives without a clear directional tilt from headlines alone."
        )
    else:
        overall_tone = "predominantly neutral"
        body = (
            f"Retrieved headlines for {symbol} are predominantly neutral ({positive_count} positive, "
            f"{neutral_count} neutral, {negative_count} negative; mean score {mean_score:+.2f}), "
            "offering no clear directional cue from headline phrasing alone."
        )

    caveats: list[str] = []
    if direct_count < total_count:
        caveats.append(
            f"Only {direct_count} of {total_count} feed item(s) explicitly mention {symbol} in the "
            "headline or summary."
        )
    if is_ambiguous:
        caveats.append(
            f"Ticker '{symbol}' is short or overlaps with common words/other exchanges, so feed "
            "items may include unrelated mentions."
        )
    if is_stale:
        caveats.append("Latest retrieved headline is over 7 days old and may reflect stale context.")

    caveats.append(
        "This is a tentative descriptive summary, not a causal claim or validated forecast, and "
        "headline sentiment is not an input to the 6-feature XGBoost model."
    )
    return overall_tone, f"{body} {' '.join(caveats)}"
