"""Correlation-ID and request-logging middleware (pure ASGI)."""

import re
import time
import uuid

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config.logging import get_logger
from app.config.settings import HttpSettings

logger = get_logger(__name__)
MILLISECONDS = 1000


class CorrelationIdMiddleware:
    """Accepts a valid inbound correlation ID (or generates one), binds it to log context, echoes it back."""

    def __init__(self, app: ASGIApp, settings: HttpSettings) -> None:
        self._app = app
        self._header = settings.correlation_id_header
        self._pattern = re.compile(settings.correlation_id_pattern)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Bind a correlation ID for the request, echo it in the response and log the request."""
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        correlation_id = self._resolve(Headers(scope=scope).get(self._header))
        status_holder: dict[str, int] = {}

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                MutableHeaders(scope=message)[self._header] = correlation_id
            await send(message)

        started = time.perf_counter()
        with structlog.contextvars.bound_contextvars(correlation_id=correlation_id):
            try:
                await self._app(scope, receive, send_with_header)
            finally:
                logger.info(
                    "http_request",
                    method=scope["method"],
                    path=scope["path"],
                    status=status_holder.get("status"),
                    duration_ms=round((time.perf_counter() - started) * MILLISECONDS, 2),
                )

    def _resolve(self, inbound: str | None) -> str:
        """Use the caller's ID only if it is well-formed; otherwise generate one (prevents log injection)."""
        return inbound if inbound and self._pattern.fullmatch(inbound) else uuid.uuid4().hex
