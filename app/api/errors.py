"""Maps application errors to RFC 7807 problem responses through a dispatch map (no if/else chains)."""

from http import HTTPStatus

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.config.logging import get_logger
from app.core.errors import (
    AuthenticationError,
    CCOError,
    ConfigurationError,
    ConflictError,
    NotFoundError,
    PayloadTooLargeError,
    PersistenceError,
    ProviderError,
    ProviderTimeoutError,
    RemediationError,
    ValidationError,
)

logger = get_logger(__name__)
PROBLEM_CONTENT_TYPE = "application/problem+json"

_STATUS_BY_ERROR: dict[type[CCOError], HTTPStatus] = {
    ValidationError: HTTPStatus.UNPROCESSABLE_ENTITY,
    AuthenticationError: HTTPStatus.UNAUTHORIZED,
    RemediationError: HTTPStatus.UNPROCESSABLE_ENTITY,
    PayloadTooLargeError: HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
    NotFoundError: HTTPStatus.NOT_FOUND,
    ConflictError: HTTPStatus.CONFLICT,
    PersistenceError: HTTPStatus.SERVICE_UNAVAILABLE,
    ConfigurationError: HTTPStatus.INTERNAL_SERVER_ERROR,
    ProviderError: HTTPStatus.BAD_GATEWAY,
    ProviderTimeoutError: HTTPStatus.GATEWAY_TIMEOUT,
}


def status_for(error: CCOError) -> HTTPStatus:
    """Most specific mapped status for an error (walks the MRO, so subclasses inherit mappings)."""
    mapped = (_STATUS_BY_ERROR.get(cls) for cls in type(error).__mro__)
    return next((status for status in mapped if status is not None), HTTPStatus.INTERNAL_SERVER_ERROR)


def problem(status: HTTPStatus, detail: str) -> JSONResponse:
    """RFC 7807 body. Internal details are never included for 5xx responses."""
    correlation_id = structlog.contextvars.get_contextvars().get("correlation_id")
    body = {
        "type": "about:blank",
        "title": status.phrase,
        "status": status.value,
        "detail": detail,
        "correlation_id": correlation_id,
    }
    return JSONResponse(body, status_code=status.value, media_type=PROBLEM_CONTENT_TYPE)


async def _handle_app_error(_request: Request, exc: Exception) -> JSONResponse:
    error = exc if isinstance(exc, CCOError) else CCOError(str(exc))
    status = status_for(error)
    server_side = status >= HTTPStatus.INTERNAL_SERVER_ERROR
    logger.warning("request_failed", error=type(error).__name__, status=status.value, exc_info=server_side)
    return problem(status, status.phrase if server_side else str(error))


async def _handle_unexpected(_request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled_exception", error=type(exc).__name__, exc_info=exc)
    return problem(HTTPStatus.INTERNAL_SERVER_ERROR, HTTPStatus.INTERNAL_SERVER_ERROR.phrase)


def register_error_handlers(app: FastAPI) -> None:
    """Install the application-error and catch-all handlers."""
    app.add_exception_handler(CCOError, _handle_app_error)
    app.add_exception_handler(Exception, _handle_unexpected)
