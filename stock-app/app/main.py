"""FastAPI application entrypoint and HTTP/API routes."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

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
from app.model import DirectionModel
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
        "current_year": datetime.now(timezone.utc).year,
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
    loaded_model = model or DirectionModel.load_from_path(resolved_settings.model_path)
    resolved_fetcher = fetcher or YFinanceHistoryFetcher()
    service = PredictionService(
        model=loaded_model,
        fetcher=resolved_fetcher,
        news_service=NewsService(fetcher=news_fetcher, min_request_interval_seconds=0 if isinstance(news_fetcher, EquityHeadlines) else 5),
        history_period=resolved_settings.history_period,
        max_staleness_days=resolved_settings.max_staleness_days,
    )

    app = FastAPI(
        title="Pooled Equity Direction Research App",
        version="1.0.0",
        description=(
            "Experimental next-session adjusted-close direction scorer reproducing the "
            "pooled XGBoost research pipeline. Research only, not trading advice."
        ),
    )
    app.state.settings = resolved_settings
    app.state.model = loaded_model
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

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> Response:
        accept = (request.headers.get("accept") or "").lower()
        wants_html = (
            exc.status_code == 404
            and not request.url.path.startswith("/api/")
            and not request.url.path.startswith("/static/")
            and ("text/html" in accept or accept in ("", "*/*"))
        )
        if wants_html:
            context = _base_template_context(request)
            context["missing_path"] = request.url.path
            return templates.TemplateResponse(
                request=request, name="404.html", context=context, status_code=404
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": "not_found" if exc.status_code == 404 else f"http_{exc.status_code}",
                    "message": str(exc.detail or "Request could not be completed."),
                }
            },
        )

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Response:
        """Serve compressed favicon from static assets to prevent /favicon.ico 404s."""
        ico_path = STATIC_DIR / "favicon.ico"
        return FileResponse(ico_path, media_type="image/x-icon")

    @app.get("/health")
    def health(response: Response) -> dict[str, Any]:
        """Shallow readiness check; also supports the static launch page."""
        # Only this read-only route is exposed to the GitHub Pages origin.
        response.headers["Access-Control-Allow-Origin"] = "https://breakingmach.github.io"
        response.headers["Cache-Control"] = "no-store"
        return {
            "status": "ok",
            "model_loaded": True,
            "model_file": loaded_model.model_path.name,
            "features_in_order": list(FEATURE_COLUMNS),
            "disclaimer": DISCLAIMER_SCORE_LABEL,
            "generalization_warning": GENERALIZATION_WARNING,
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

    @app.post("/api/predict")
    def api_predict(payload: PredictRequest) -> JSONResponse:
        """Validate ticker, fetch completed daily history via yfinance, and return score."""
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
                res = service.predict(cleaned)
                context["symbol"] = res.symbol
                context["result"] = _result_payload_for_view(res)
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
            res = service.predict(symbol)
            context["symbol"] = res.symbol
            context["result"] = _result_payload_for_view(res)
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
