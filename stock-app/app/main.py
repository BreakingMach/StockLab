"""FastAPI application entrypoint and HTTP/API routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from app.chart import build_terminal_chart_payload
from app.config import (
    DISCLAIMER_HEADLINE,
    DISCLAIMER_SCORE_LABEL,
    EXAMPLE_SYMBOLS,
    FEATURE_COLUMNS,
    GENERALIZATION_WARNING,
    MODEL_PROVENANCE,
    NON_SUBSTITUTION_NOTICE,
    Settings,
    get_settings,
)
from app.errors import AppError
from app.market_data import HistoryFetcher, YFinanceHistoryFetcher
from app.price_forecast import PriceForecastModel, PRICE_FEATURES, PRICE_MODEL_PATH, HISTORY_PERIOD, PRICE_MODEL_NOTICE
from app.model import DirectionModel, LazyDirection
from app.news import NewsFetcher, NewsService
from app.service import PredictionResult, PredictionService
from app.xagusd import inspect_xagusd_status

APP_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"


class PredictRequest(BaseModel):
    """JSON request body for POST /api/predict."""

    symbol: str = Field(..., max_length=64)


def _base_template_context(request: Request) -> dict[str, Any]:
    """Return shared read-only template context used on all HTML responses."""
    return {
        "request": request,
        "example_symbols": EXAMPLE_SYMBOLS,
        "disclaimer_headline": DISCLAIMER_HEADLINE,
        "disclaimer_score_label": DISCLAIMER_SCORE_LABEL,
        "generalization_warning": GENERALIZATION_WARNING,
        "non_substitution_notice": NON_SUBSTITUTION_NOTICE,
        "provenance": MODEL_PROVENANCE,
        "feature_columns": FEATURE_COLUMNS,
        "xagusd_status": inspect_xagusd_status().to_api_dict(),
    }


def _result_payload_for_view(result: PredictionResult) -> dict[str, Any]:
    """Attach candlestick / close-only chart payload and formatting to response."""
    from .research import estimate
    payload = result.to_api_dict()
    payload["calibrated"] = estimate(result.features, result.symbol)
    from .signal import decision
    payload["signal"] = decision(result.recent_series, payload["calibrated"]["up"], result.news)
    payload["latest_adjusted_close_formatted"] = result.latest_adjusted_close_formatted
    payload["chart"] = build_terminal_chart_payload(
        symbol=result.symbol,
        latest_date=result.latest_data_date,
        recent_series=result.recent_series,
        ohlc_bars=result.ohlc_bars,
        ohlc_available=result.ohlc_available,
        skipped_ohlc_bars=result.skipped_ohlc_bars,
        has_volume=result.has_volume,
    )
    return payload


def create_app(
    *,
    settings: Settings | None = None,
    model: DirectionModel | None = None,
    fetcher: HistoryFetcher | None = None,
    news_fetcher: NewsFetcher | None = None,
) -> FastAPI:
    """Create and configure the FastAPI research application."""
    resolved_settings = settings or get_settings()
    loaded_model = model or LazyDirection(resolved_settings.model_path)
    price_model = PriceForecastModel()
    from collections import OrderedDict
    from time import monotonic
    from threading import Lock
    cache_locks = [Lock() for _ in range(32)]
    from .market_data import validate_equity_symbol
    from .features import prepare_chart_history
    from .config import TRAIN_SYMBOLS

    class CachedHistory(YFinanceHistoryFetcher):
        # Chart and forecast share one short-lived upstream snapshot.
        def __init__(self):
            self.cache = OrderedDict()
            self.lock = Lock()

        def fetch_daily_history(self, symbol, *, period, refresh=False):
            key = symbol, period
            requested = monotonic()
            with cache_locks[hash(key) % len(cache_locks)]:
                with self.lock:
                    saved, frame = self.cache.get(key, (0, None))
                if frame is not None and frame.attrs.get("latest"):
                    from .sessions import sessions
                    from datetime import datetime, timezone
                    latest, _ = sessions(symbol, datetime.now(timezone.utc))
                    if str(latest) != frame.attrs["latest"]:
                        frame = None
                if (frame is None or monotonic() - saved >= 60
                        or (refresh and requested >= saved)):
                    frame = super().fetch_daily_history(symbol, period=period)
                    with self.lock:
                        self.cache[key] = monotonic(), frame
                        self.cache.move_to_end(key)
                        if len(self.cache) > 32:
                            self.cache.popitem(last=False)
                return frame.copy()

    resolved_fetcher = fetcher or CachedHistory()

    def snapshot(symbol, refresh):
        if refresh and isinstance(resolved_fetcher, CachedHistory):
            return resolved_fetcher.fetch_daily_history(symbol, period=HISTORY_PERIOD, refresh=True)
        return resolved_fetcher.fetch_daily_history(symbol, period=HISTORY_PERIOD)

    service = PredictionService(
        model=loaded_model,
        fetcher=resolved_fetcher,
        news_service=NewsService(fetcher=news_fetcher, min_request_interval_seconds=0 if isinstance(news_fetcher, EquityHeadlines) else 5),
        history_period=resolved_settings.history_period,
        max_staleness_days=resolved_settings.max_staleness_days,
    )

    app = FastAPI(
        title="StockLab V3 Equity Price Research",
        version="3.0.0",
        description=(
            "Experimental V3 next-session adjusted-close price estimates and calibrated historical ranges. "
            "Legacy XGBoost direction endpoints retained for research. Not trading advice."
        ),
    )
    app.state.settings = resolved_settings
    app.state.model = loaded_model
    app.state.price_model = price_model
    app.state.service = service

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        if request.url.path.startswith("/api/"):
            return JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "code": "invalid_request",
                        "message": "Provide a JSON body with a 'symbol' string.",
                        "detail": str(exc.errors()),
                    }
                },
            )
        return JSONResponse(status_code=422, content={"detail": exc.errors()})

    @app.get("/health")
    def health(response: Response) -> dict[str, Any]:
        """Shallow readiness check; also supports the static launch page."""
        # Only this read-only route is exposed to the GitHub Pages origin.
        response.headers["Access-Control-Allow-Origin"] = "https://breakingmach.github.io"
        response.headers["Cache-Control"] = "no-store"
        return {
            "status": "ok",
            "model_loaded": True,
            "model_file": PRICE_MODEL_PATH.name,
            "active_model": "StockLab V3 Ridge",
            "legacy_model_file": loaded_model.model_path.name,
            "price_model_file": PRICE_MODEL_PATH.name,
            "price_model_loaded": True,
            "price_features_in_order": list(PRICE_FEATURES),
            "features_in_order": list(PRICE_FEATURES),
            "legacy_features_in_order": list(FEATURE_COLUMNS),
            "disclaimer": PRICE_MODEL_NOTICE,
            "generalization_warning": "V3 test did not demonstrate a statistically reliable predictive edge.",
        }

    @app.get("/api/provenance")
    def api_provenance() -> dict[str, Any]:
        """Return model provenance, evaluation metrics, and research limitations."""
        return dict(MODEL_PROVENANCE)

    @app.get("/api/xagusd/status")
    def api_xagusd_status() -> dict[str, Any]:
        """Return spot XAG/USD availability and configuration requirements."""
        return inspect_xagusd_status().to_api_dict()

    @app.get("/model", response_class=HTMLResponse)
    def model_page(request: Request):
        from .research import audit_report
        context = _base_template_context(request)
        context["audit"] = audit_report()
        import json
        context["walk"] = json.loads(PRICE_MODEL_PATH.with_name("walk.json").read_text())
        return templates.TemplateResponse(request=request, name="model.html", context=context)

    @app.get("/api/calibration")
    def calibration():
        from .research import audit_report
        return audit_report()

    @app.get("/api/spot/silver")
    def spot_silver():
        from .research import silver
        return silver()

    @app.get("/api/symbols")
    def symbols(q: str = Query(min_length=2, max_length=48)):
        from .symbols import lookup
        try:
            return {"items": lookup(q.strip().upper())}
        except Exception:
            return JSONResponse(status_code=503, content={"items": [], "error": "Search unavailable"})

    @app.get("/api/chart")
    def api_chart(symbol: str = Query(min_length=1, max_length=64), refresh: bool = False):
        """Daily adjusted prices independent of model inference and headlines."""
        try:
            ticker = validate_equity_symbol(symbol)
            prices = snapshot(ticker, refresh)
            bars, data_note = prepare_chart_history(prices, symbol=ticker,
                                                max_staleness_days=service.max_staleness_days)
            chart = build_terminal_chart_payload(
                symbol=ticker, latest_date=bars.latest_date, recent_series=bars.recent_series,
                ohlc_bars=bars.ohlc_bars, ohlc_available=bars.ohlc_available,
                skipped_ohlc_bars=bars.skipped_ohlc_bars, has_volume=bars.has_volume)
            if prices.attrs.get("source"):
                chart["source"] = prices.attrs["source"]
            if prices.attrs.get("final_exchange"):
                data_note = (f"{prices.attrs['final_exchange']} final session OHLCV for {bars.latest_date}. "
                             "Earlier adjusted prices from Yahoo Finance. " + (data_note or ""))
            return {"symbol":ticker, "fetched_at":prices.attrs.get("fetched_at"),
                    "source":prices.attrs.get("source"), "company":prices.attrs.get("company",ticker), "expected_session":prices.attrs.get("latest"), "chart":chart, "latest_data_date":bars.latest_date,
                    "completed_bars_used":bars.completed_bars_count,
                    "excluded_today_bars":bars.excluded_today_bars_count,
                    "is_training_symbol":ticker in TRAIN_SYMBOLS,
                    "recent_series":[{"date": pt.date,"close":pt.close} for pt in bars.recent_series],
                    "features":[{"name": k,"value": v} for k,v in bars.feature_values.items()],
                    "data_quality_note": data_note}
        except AppError as exc:
            return JSONResponse(status_code=exc.status_code,
                                content={"error":{"code":exc.code,"message":exc.message}})

    from concurrent.futures import ThreadPoolExecutor
    news_pool = ThreadPoolExecutor(max_workers=4)

    @app.get("/api/news")
    def headlines(symbol: str, refresh: bool = False):
        try:
            return service.news_service.get_symbol_news(validate_equity_symbol(symbol), refresh=refresh).to_api_dict()
        except Exception:
            return None

    @app.get("/api/price-forecast")
    def api_price_forecast(symbol: str = Query(min_length=1, max_length=64), include_news: bool = True, refresh: bool = False):
        """V3 is the primary UI forecast; the legacy direction API stays compatible."""
        try:
            ticker = validate_equity_symbol(symbol)
        except AppError as exc:
            return JSONResponse(status_code=exc.status_code,
                                content={"error": {"code": exc.code, "message": exc.message}})
        future = news_pool.submit(headlines, ticker) if include_news else None
        payload = {"symbol": ticker, "forecast_status": "unavailable", "forecast": None, "forecast_error": None, "news": None}
        try:
            history = snapshot(ticker, refresh)
            payload.update(source=history.attrs.get("source"), fetched_at=history.attrs.get("fetched_at"),
                           expected_session=history.attrs.get("latest"))
            if history.attrs.get("latest") and "Close" in history:
                through = history.loc[:history.attrs["latest"], "Close"].dropna()
                payload["latest_data_date"] = str(through.index[-1].date()) if len(through) else None
            payload["forecast"] = price_model.predict(
                history, ticker, max_staleness_days=service.max_staleness_days)
            payload["forecast_status"] = "ok"
        except AppError as exc:
            payload["forecast_error"] = {"code": exc.code, "message": exc.message}
        try:
            payload["news"] = future.result(timeout=7) if future else None
        except Exception:
            if future:
                future.cancel()
            # A news outage must never turn into a fabricated score or hide the price forecast.
            payload["news"] = None
        return payload

    @app.get("/api/price-model")
    def api_price_model():
        return {"report": price_model.artifact["report"],
                "provenance": price_model.artifact["provenance"],
                "features": list(PRICE_FEATURES)}

    @app.post("/api/predict")
    def api_predict(payload: PredictRequest) -> JSONResponse:
        """Legacy V1 direction score, retained for reproducibility and API compatibility."""
        try:
            result = service.predict(payload.symbol)
        except AppError as exc:
            return JSONResponse(
                status_code=exc.status_code,
                content={
                    "error": {
                        "code": exc.code,
                        "message": exc.message,
                        "detail": exc.detail,
                    }
                },
            )
        return JSONResponse(status_code=200, content=_result_payload_for_view(result))

    @app.get("/", response_class=HTMLResponse)
    def index_get(
        request: Request,
        symbol: str | None = Query(default=None),
    ) -> HTMLResponse:
        """Render the research workbench page, optionally scoring a ?symbol= query."""
        context = _base_template_context(request)
        cleaned = (symbol or "").strip().upper()
        context["symbol"] = cleaned
        context["result"] = None
        context["error"] = None
        status_code = 200

        if symbol is not None and cleaned != "":
            try:
                context["symbol"] = validate_equity_symbol(cleaned)
                snapshot = api_chart(context["symbol"])
                if isinstance(snapshot, dict):
                    context["chart_preview"] = snapshot
            except AppError as exc:
                context["error"] = {
                    "code": exc.code,
                    "message": exc.message,
                    "detail": exc.detail,
                }
                status_code = exc.status_code

        return templates.TemplateResponse(
            request=request, name="index.html", context=context, status_code=status_code
        )

    @app.post("/", response_class=HTMLResponse)
    def index_post(
        request: Request,
        symbol: str = Form(default=""),
    ) -> HTMLResponse:
        """Handle progressive-enhancement HTML form submissions without JavaScript."""
        context = _base_template_context(request)
        cleaned = (symbol or "").strip().upper()
        context["symbol"] = cleaned
        context["result"] = None
        context["error"] = None
        status_code = 200

        try:
            ticker = validate_equity_symbol(symbol)
            context["symbol"] = ticker
            v3 = api_price_forecast(ticker)
            if isinstance(v3, dict):
                context["price_result"] = v3
            snapshot = api_chart(ticker)
            if isinstance(snapshot, dict):
                context["chart_preview"] = snapshot
        except AppError as exc:
            context["error"] = {
                "code": exc.code,
                "message": exc.message,
                "detail": exc.detail,
            }
            status_code = exc.status_code

        return templates.TemplateResponse(
            request=request, name="index.html", context=context, status_code=status_code
        )

    return app


from .news import EquityHeadlines
import os
app = create_app(news_fetcher=EquityHeadlines() if not os.getenv("NEWS_PROVIDER") else None)
