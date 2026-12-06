"""FastAPI application factory and ASGI entry point (`uvicorn app.api.main:app`)."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import Depends, FastAPI

from app.api.errors import register_error_handlers
from app.api.middleware import CorrelationIdMiddleware
from app.api.routes import analysis, findings, health, remediation, rules, summary, sync, uploads
from app.api.security import require_api_key
from app.bootstrap import build_container
from app.config.logging import configure_logging, get_logger
from app.config.settings import Settings, get_settings

logger = get_logger(__name__)


def _build_lifespan(settings: Settings) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    """Startup: build the dependency container (creates tables). Shutdown: release its resources."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        container = build_container(settings)
        app.state.container = container
        logger.info("app_started", environment=settings.environment)
        try:
            yield
        finally:
            container.close()
            logger.info("app_stopped")

    return lifespan


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app with all routers mounted under the configured API prefix.

    Args:
        settings: Optional settings override (tests); defaults to the cached process settings.

    Returns:
        A configured FastAPI instance. OpenAPI UI is served at /docs.
    """
    resolved = settings or get_settings()
    configure_logging(resolved.logging)
    app = FastAPI(title=resolved.app_name, version=resolved.app_version, lifespan=_build_lifespan(resolved))
    app.state.settings = resolved
    app.add_middleware(CorrelationIdMiddleware, settings=resolved.http)
    register_error_handlers(app)
    app.include_router(health.router, prefix=resolved.api_v1_prefix)
    routers = (
        uploads.router, analysis.router, findings.router, remediation.router, rules.router, summary.router, sync.router
    )  # fmt: skip
    for router in routers:
        app.include_router(router, prefix=resolved.api_v1_prefix, dependencies=[Depends(require_api_key)])
    return app


app = create_app()
