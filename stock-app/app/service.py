"""End-to-end prediction orchestration combining validation, fetch, features, and scoring."""

from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

from app.config import (
    DEFAULT_MAX_STALENESS_DAYS,
    DISCLAIMER_SCORE_LABEL,
    FEATURE_COLUMNS,
    FEATURE_SPECS,
    GENERALIZATION_WARNING,
    NON_SUBSTITUTION_NOTICE,
    TRAIN_SYMBOLS,
)
from app.features import OhlcBar, PricePoint, prepare_latest_inference_row
from app.market_data import HistoryFetcher, validate_equity_symbol
from app.model import DirectionModel
from app.news import NewsPanelResult, NewsService


@dataclass(frozen=True)
class FeatureReading:
    """Single formatted feature measurement for UI and API rendering."""

    name: str
    label: str
    formula: str
    value: float
    formatted: str


@dataclass(frozen=True)
class PredictionResult:
    """Complete research prediction payload and metadata for a validated equity ticker."""

    symbol: str
    latest_data_date: str
    latest_adjusted_close: float
    latest_adjusted_close_formatted: str
    up_score: float
    down_or_flat_score: float
    up_percent: str
    down_or_flat_percent: str
    completed_bars_used: int
    excluded_today_bars: int
    data_age_days: int
    is_training_symbol: bool
    symbol_cohort_note: str
    next_session_note: str
    score_disclaimer: str
    generalization_warning: str
    non_substitution_notice: str
    features: tuple[FeatureReading, ...]
    recent_series: tuple[PricePoint, ...]
    ohlc_bars: tuple[OhlcBar, ...]
    ohlc_available: bool
    skipped_ohlc_bars: int
    has_volume: bool
    news: NewsPanelResult

    def to_api_dict(self) -> dict[str, object]:
        """Serialize prediction response into a clean JSON-ready dictionary."""
        return {
            "symbol": self.symbol,
            "latest_data_date": self.latest_data_date,
            "latest_adjusted_close": self.latest_adjusted_close,
            "up_score": self.up_score,
            "down_or_flat_score": self.down_or_flat_score,
            "up_percent": self.up_percent,
            "down_or_flat_percent": self.down_or_flat_percent,
            "completed_bars_used": self.completed_bars_used,
            "excluded_today_bars": self.excluded_today_bars,
            "data_age_days": self.data_age_days,
            "is_training_symbol": self.is_training_symbol,
            "symbol_cohort_note": self.symbol_cohort_note,
            "next_session_note": self.next_session_note,
            "score_disclaimer": self.score_disclaimer,
            "generalization_warning": self.generalization_warning,
            "non_substitution_notice": self.non_substitution_notice,
            "feature_order": list(FEATURE_COLUMNS),
            "features": [asdict(item) for item in self.features],
            "recent_series": [asdict(point) for point in self.recent_series],
            "news": self.news.to_api_dict(),
        }


def _format_feature_value(name: str, value: float) -> str:
    """Format feature values consistently (percentages for returns/deviations, std for vol)."""
    if name == "volatility_20":
        return f"{value * 100:.2f}%"
    sign = "+" if value > 0 else ""
    return f"{sign}{value * 100:.2f}%"


class PredictionService:
    """Coordinates symbol validation, completed-bar fetching, feature computation, and scoring."""

    def __init__(
        self,
        *,
        model: DirectionModel,
        fetcher: HistoryFetcher,
        news_service: NewsService | None = None,
        history_period: str = "6mo",
        max_staleness_days: int = DEFAULT_MAX_STALENESS_DAYS,
    ) -> None:
        self.model = model
        self.fetcher = fetcher
        self.news_service = news_service or NewsService()
        self.history_period = history_period
        self.max_staleness_days = max_staleness_days

    def predict(
        self, raw_symbol: str, *, as_of: pd.Timestamp | None = None
    ) -> PredictionResult:
        """Validate symbol, fetch history, compute features without lookahead, and score."""
        symbol = validate_equity_symbol(raw_symbol)
        prices = self.fetcher.fetch_daily_history(symbol, period=self.history_period)
        feat_result = prepare_latest_inference_row(
            prices,
            symbol=symbol,
            as_of=as_of,
            max_staleness_days=self.max_staleness_days,
        )
        up_score, down_score = self.model.predict_up_down_scores(feat_result.feature_row)
        news_result = self.news_service.get_symbol_news(symbol)

        up_pct_num = round(up_score * 100.0, 1)
        down_pct_num = round(100.0 - up_pct_num, 1)

        is_train = symbol in TRAIN_SYMBOLS
        if is_train:
            cohort_note = (
                f"{symbol} is one of the 4 symbols used in the final pooled model refit "
                "through 2026-12-23 (in-sample for historical dates through refit)."
            )
        else:
            cohort_note = (
                f"{symbol} is outside the 4-symbol training pool (MSFT, JPM, INFY.NS, HINDCOPPER.NS). "
                "Cross-symbol generalization is unproven."
            )

        next_session_note = (
            f"Score applies to the next trading session after {feat_result.latest_date}. "
            "Depending on exchange hours and market holidays, that session may already be "
            "underway or finished; today's incomplete bar is excluded."
        )

        readings = tuple(
            FeatureReading(
                name=spec.name,
                label=spec.label,
                formula=spec.formula,
                value=feat_result.feature_values[spec.name],
                formatted=_format_feature_value(
                    spec.name, feat_result.feature_values[spec.name]
                ),
            )
            for spec in FEATURE_SPECS
        )

        return PredictionResult(
            symbol=symbol,
            latest_data_date=feat_result.latest_date,
            latest_adjusted_close=feat_result.latest_close,
            latest_adjusted_close_formatted=f"{feat_result.latest_close:,.2f}",
            up_score=up_score,
            down_or_flat_score=down_score,
            up_percent=f"{up_pct_num:.1f}%",
            down_or_flat_percent=f"{down_pct_num:.1f}%",
            completed_bars_used=feat_result.completed_bars_count,
            excluded_today_bars=feat_result.excluded_today_bars_count,
            data_age_days=feat_result.age_days,
            is_training_symbol=is_train,
            symbol_cohort_note=cohort_note,
            next_session_note=next_session_note,
            score_disclaimer=DISCLAIMER_SCORE_LABEL,
            generalization_warning=GENERALIZATION_WARNING,
            non_substitution_notice=NON_SUBSTITUTION_NOTICE,
            features=readings,
            recent_series=feat_result.recent_series,
            ohlc_bars=feat_result.ohlc_bars,
            ohlc_available=feat_result.ohlc_available,
            skipped_ohlc_bars=feat_result.skipped_ohlc_bars,
            has_volume=feat_result.has_volume,
            news=news_result,
        )
