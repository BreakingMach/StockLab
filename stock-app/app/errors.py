"""Typed domain errors for clean HTTP status mapping and user messages."""

from __future__ import annotations


class AppError(Exception):
    """Base error carrying an HTTP status code, stable code, and user message."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "app_error",
        status_code: int = 400,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.detail = detail


class InvalidSymbolError(AppError):
    """Raised when the user supplies an empty or syntactically invalid ticker."""

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(
            message, code="invalid_symbol", status_code=400, detail=detail
        )


class UnsupportedInstrumentError(AppError):
    """Raised for non-equity symbols (e.g., XAGUSD spot, FX, futures, indices)."""

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(
            message, code="unsupported_instrument", status_code=422, detail=detail
        )


class SymbolNotFoundError(AppError):
    """Raised when Yahoo Finance returns no daily price rows for a ticker."""

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(
            message, code="symbol_not_found", status_code=404, detail=detail
        )


class InsufficientDataError(AppError):
    """Raised when completed daily history is shorter or has invalid values."""

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(
            message, code="insufficient_data", status_code=422, detail=detail
        )


class StaleDataError(AppError):
    """Raised when the latest completed daily bar is older than allowed."""

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(
            message, code="stale_data", status_code=422, detail=detail
        )


class DataProviderUnavailableError(AppError):
    """Raised when yfinance is not available in the runtime environment."""

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(
            message,
            code="data_provider_unavailable",
            status_code=503,
            detail=detail,
        )


class DataProviderError(AppError):
    """Raised when fetching history from Yahoo Finance fails unexpectedly."""

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(
            message, code="data_provider_error", status_code=502, detail=detail
        )


class ModelLoadError(AppError):
    """Raised when the serialized XGBoost model cannot be loaded or verified."""

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(
            message, code="model_load_error", status_code=500, detail=detail
        )
