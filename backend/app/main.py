"""FastAPI application factory and ASGI entrypoint."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.container import ServiceContainer, build_default_container
from app.api.error_handlers import register_exception_handlers
from app.api.router import build_api_router
from app.core.config import Settings, get_settings
from app.core.errors import ServiceUnavailableError
from app.core.logging import APP_LOGGER_NAME, configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.rate_limit import RateLimitMiddleware
from app.infrastructure.observability import LangfuseCompatibleTracer


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    logger = logging.getLogger(APP_LOGGER_NAME)
    container = getattr(app.state, "container", None)
    if isinstance(container, ServiceContainer):
        if container.database_manager is not None:
            try:
                container.database_manager.initialize()
                await container.realtime_broker.initialize_cursor()
            except ServiceUnavailableError as exc:
                logger.error(
                    "Database pool not initialized at startup; readiness will fail closed",
                    extra={"context": {"code": exc.code}},
                )
        context: dict[str, object] = {
            "environment": container.settings.environment.value,
            "version": container.settings.app_version,
            "persistence_backend": container.settings.resolved_persistence_backend,
        }
    else:
        context = {"container_initialized": False}

    logger.info("Starting TakrarSetu backend service", extra={"context": context})
    try:
        yield
    finally:
        logger.info("Shutting down TakrarSetu backend service")
        if isinstance(container, ServiceContainer):
            await container.realtime_broker.aclose()
            if isinstance(container.observability_tracer, LangfuseCompatibleTracer):
                try:
                    await container.observability_tracer.flush_async(timeout_seconds=2.0)
                except Exception:
                    logger.warning("Langfuse shutdown flush skipped cleanly")
            await container.aclose()


def create_app(
    *,
    settings: Settings | None = None,
    container: ServiceContainer | None = None,
) -> FastAPI:
    """Create and configure a testable FastAPI application instance."""
    resolved_settings = settings or (
        container.settings if container is not None else get_settings()
    )
    resolved_container = container or build_default_container(resolved_settings)

    configure_logging(
        level=resolved_settings.log_level,
        log_format=resolved_settings.log_format,
    )

    fastapi_app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        lifespan=_lifespan,
    )
    fastapi_app.state.container = resolved_container

    if resolved_settings.rate_limit_enabled:
        fastapi_app.add_middleware(
            RateLimitMiddleware,
            enabled=True,
            requests_per_minute=resolved_settings.rate_limit_requests_per_minute,
            auth_requests_per_minute=resolved_settings.rate_limit_auth_requests_per_minute,
            trust_proxy_headers=resolved_settings.trust_proxy_headers,
            trusted_proxy_ips=tuple(resolved_settings.trusted_proxy_ips),
        )

    # Outside the rate limiter, so a 429 still carries CORS headers and a preflight
    # is not counted as a second request.
    if resolved_settings.cors_allowed_origins:
        fastapi_app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_allowed_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "Authorization", "Content-Type", "X-Request-ID", "Last-Event-ID",
                "X-Evidence-Filename",
            ],
        )

    # Ensure verified WhatsApp draft links and errors are never cached by browsers or proxies.
    @fastapi_app.middleware("http")
    async def whatsapp_draft_no_store(request: object, call_next: object) -> object:
        from collections.abc import Awaitable, Callable

        from fastapi import Request, Response

        req: Request = request  # type: ignore[assignment]
        nxt: Callable[[Request], Awaitable[Response]] = call_next  # type: ignore[assignment]
        response = await nxt(req)
        if str(getattr(getattr(req, "url", None), "path", "")).startswith(
            "/api/v1/intake/whatsapp-draft"
        ):
            response.headers["Cache-Control"] = "private, no-store"
            response.headers["Pragma"] = "no-cache"
        return response

    # Added after CORS so RequestContextMiddleware runs outermost and guarantees
    # X-Request-ID correlation and baseline security headers on every HTTP response.
    fastapi_app.add_middleware(
        RequestContextMiddleware,
        hsts_enabled=resolved_settings.is_production,
    )

    register_exception_handlers(fastapi_app)
    fastapi_app.include_router(build_api_router(resolved_settings.api_v1_prefix))
    return fastapi_app


app = create_app()
