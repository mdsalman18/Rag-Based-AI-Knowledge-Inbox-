import logging
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.logging_config import request_id_var

logger = logging.getLogger("app.errors")


class AppError(Exception):
    """Base application exception mapped to a structured JSON error."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class InvalidUrlError(AppError):
    def __init__(self, message: str = "URL is not allowed.") -> None:
        super().__init__(400, "invalid_url", message)


class ContentTooLargeError(AppError):
    def __init__(self, message: str = "Content exceeds maximum allowed size.") -> None:
        super().__init__(413, "content_too_large", message)


class RateLimitError(AppError):
    def __init__(self, message: str = "AI provider rate limit exceeded. Please try again shortly.") -> None:
        super().__init__(429, "rate_limit", message)


class AIProviderError(AppError):
    def __init__(self, message: str = "AI provider request failed.") -> None:
        super().__init__(502, "ai_provider_error", message)


def _error_body(code: str, message: str, request: Request) -> dict:
    req_id = getattr(request.state, "request_id", None) or request_id_var.get("-")
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": req_id,
        }
    }


def register_error_handlers(app: FastAPI) -> None:
    """Register unified JSON error handlers on the FastAPI app."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(exc.code, exc.message, request),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(part) for part in first.get("loc", []) if part != "body")
        msg = first.get("msg", "Invalid request input.")
        detail = f"{loc}: {msg}" if loc else msg
        return JSONResponse(
            status_code=422,
            content=_error_body("validation_error", detail, request),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body("http_error", str(exc.detail), request),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server error")
        return JSONResponse(
            status_code=500,
            content=_error_body("internal_error", "An unexpected error occurred.", request),
        )

