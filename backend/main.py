"""FastAPI entry point and application factory for CompetitorIQ Stage 4 Backend Core."""

import logging
from contextlib import asynccontextmanager
from typing import Any, Callable, Optional

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from backend.config import get_settings, is_placeholder
from backend.database import SessionLocal, _sanitize_db_error, init_db
from backend.routers import (
    chat,
    comparison,
    competitors,
    dashboard,
    health,
    insights,
    intelligence,
    monitoring,
    notifications,
    reports,
    settings as settings_router,
    system,
    timeline,
)
from backend.security import AppRateLimitState
from backend.services.competitor_service import seed_default_competitors_if_empty
from backend.services.scheduler_service import MonitoringSchedulerService
from backend.services.settings_service import AppSettingsService, DEFAULT_APP_SETTINGS_PATH

logger = logging.getLogger(__name__)


class _PayloadTooLargeError(Exception):
    """Sentinel raised inside ASGI body wrapper when request exceeds configured cap."""


class MaxBodySizeMiddleware:
    """Pure ASGI middleware enforcing a strict request body cap (HTTP 413).

    Buffers chunks upfront up to `max_bytes + 1` bytes before invoking the FastAPI
    router so chunked or malformed `Content-Length` oversized payloads consistently
    return HTTP 413 rather than reaching FastAPI's body-parser HTTP 400 fallback.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    @staticmethod
    def _too_large_response(max_bytes: int) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            content={
                "error": "payload_too_large",
                "detail": (
                    f"Request body exceeds maximum allowed size of "
                    f"{max_bytes} bytes."
                ),
            },
        )

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method") or "GET").upper()
        if method not in ("POST", "PUT", "PATCH"):
            await self.app(scope, receive, send)
            return

        max_bytes = get_settings().max_request_body_bytes
        for header_name, header_value in scope.get("headers") or []:
            if header_name.lower() == b"content-length":
                try:
                    content_length = int(header_value.decode("ascii").strip())
                except ValueError:
                    content_length = 0
                if content_length > max_bytes:
                    resp = self._too_large_response(max_bytes)
                    await resp(scope, receive, send)
                    return

        buffered_chunks: list[bytes] = []
        received_bytes = 0
        disconnected = False

        while True:
            message = await receive()
            msg_type = message.get("type")
            if msg_type == "http.disconnect":
                disconnected = True
                break
            if msg_type != "http.request":
                continue

            chunk = message.get("body") or b""
            received_bytes += len(chunk)
            if received_bytes > max_bytes:
                resp = self._too_large_response(max_bytes)
                await resp(scope, receive, send)
                return

            if chunk:
                buffered_chunks.append(chunk)
            if not message.get("more_body", False):
                break

        full_body = b"".join(buffered_chunks)
        body_delivered = False

        async def _replay_receive() -> dict:
            nonlocal body_delivered
            if not body_delivered:
                body_delivered = True
                return {
                    "type": "http.request",
                    "body": full_body,
                    "more_body": False,
                }
            if disconnected:
                return {"type": "http.disconnect"}
            return await receive()

        await self.app(scope, _replay_receive, send)


class SecurityHeadersMiddleware:
    """Pure ASGI middleware appending baseline browser & API security headers."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path") or "")

        async def _send_with_headers(message: dict) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers") or [])
                existing_keys = {k.lower() for k, _ in headers}

                defaults = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"),
                    (b"permissions-policy", b"geolocation=(), microphone=(), camera=()"),
                ]
                if path.startswith("/api/"):
                    defaults.append((b"cache-control", b"no-store"))

                for key, val in defaults:
                    if key not in existing_keys:
                        headers.append((key, val))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, _send_with_headers)


def _ensure_backend_logging() -> None:
    """Attach concise INFO stream handlers for backend and ai_engine when running under uvicorn."""
    root_logger = logging.getLogger()
    if root_logger.handlers:
        return
    for logger_name in ("backend", "ai_engine"):
        pkg_logger = logging.getLogger(logger_name)
        if not pkg_logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s - %(message)s"))
            pkg_logger.addHandler(handler)
            pkg_logger.setLevel(logging.INFO)
            pkg_logger.propagate = False


def create_app(
    init_database: bool = True,
    seed_defaults: bool = True,
    enable_scheduler: Optional[bool] = None,
    monitoring_interval_minutes: Optional[int] = None,
    scheduler_service: Optional[MonitoringSchedulerService] = None,
) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    _ensure_backend_logging()
    settings = get_settings()
    resolved_enabled = enable_scheduler
    resolved_interval = monitoring_interval_minutes
    if (
        scheduler_service is None
        and enable_scheduler is None
        and monitoring_interval_minutes is None
        and DEFAULT_APP_SETTINGS_PATH.exists()
    ):
        persisted_prefs, _ = AppSettingsService.load_preferences()
        resolved_enabled = persisted_prefs.monitoring_enabled
        resolved_interval = persisted_prefs.monitoring_interval_minutes

    resolved_scheduler = scheduler_service or MonitoringSchedulerService(
        enabled=resolved_enabled,
        interval_minutes=resolved_interval,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if init_database:
            try:
                init_db()
                if seed_defaults:
                    db = SessionLocal()
                    try:
                        seeded = seed_default_competitors_if_empty(db)
                        if seeded > 0:
                            logger.info("Seeded %d default AI competitors into MySQL.", seeded)
                    finally:
                        db.close()
            except SQLAlchemyError as exc:
                secret = settings.mysql_password.get_secret_value()
                logger.warning(
                    "Database initialization deferred or failed during startup: %s",
                    _sanitize_db_error(exc, secret),
                )

        admin_key_val = settings.admin_api_key.get_secret_value().strip()
        if not admin_key_val or is_placeholder(admin_key_val):
            if settings.is_production():
                logger.warning(
                    "SECURITY WARNING: ADMIN_API_KEY is missing in APP_ENV=production. "
                    "All protected admin write endpoints will fail closed (HTTP 401)."
                )
            elif settings.is_development():
                logger.info(
                    "ADMIN_API_KEY is unset in APP_ENV=development; local dev bypass active."
                )

        app.state.monitoring_scheduler = resolved_scheduler
        app.state.rate_limit_state = AppRateLimitState()
        resolved_scheduler.start()
        try:
            yield
        finally:
            resolved_scheduler.shutdown()

    expose_docs = settings.resolve_expose_api_docs()
    application = FastAPI(
        title=f"{settings.app_name} API",
        description=(
            "AI-powered Competitive Intelligence Platform connecting public source "
            "collection, Groq structured extraction, Hindsight Cloud persistent memory, "
            "and MySQL 8 persistence."
        ),
        version="0.4.0",
        docs_url="/docs" if expose_docs else None,
        redoc_url="/redoc" if expose_docs else None,
        openapi_url="/openapi.json" if expose_docs else None,
        lifespan=lifespan,
    )
    application.state.rate_limit_state = AppRateLimitState()

    cors_origins = settings.allowed_cors_origins()
    # Starlette wraps later-added middleware outermost:
    # SecurityHeadersMiddleware (outermost) -> CORSMiddleware -> MaxBodySizeMiddleware -> Router
    application.add_middleware(MaxBodySizeMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept", "X-Admin-Key"],
        expose_headers=["Content-Disposition", "X-Report-Id", "Retry-After"],
    )
    application.add_middleware(SecurityHeadersMiddleware)

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": "validation_error",
                "detail": jsonable_encoder(exc.errors()),
            },
        )

    @application.exception_handler(SQLAlchemyError)
    async def sqlalchemy_exception_handler(
        _request: Request, exc: SQLAlchemyError
    ) -> JSONResponse:
        secret = get_settings().mysql_password.get_secret_value()
        logger.error("Database error: %s", _sanitize_db_error(exc, secret))
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "error": "database_error",
                "detail": "Database operation failed. Check MySQL connectivity and constraints.",
            },
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        _request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception("Unhandled application error: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "internal_server_error",
                "detail": "An unexpected internal server error occurred.",
            },
        )

    application.include_router(health.router)
    application.include_router(system.router)
    application.include_router(competitors.router)
    application.include_router(monitoring.router)
    application.include_router(intelligence.router)
    application.include_router(dashboard.router)
    application.include_router(insights.router)
    application.include_router(comparison.router)
    application.include_router(timeline.router)
    application.include_router(chat.router)
    application.include_router(reports.router)
    application.include_router(settings_router.router)
    application.include_router(notifications.router)

    @application.get("/", tags=["Root"], summary="CompetitorIQ API root metadata")
    def read_root():
        return {
            "app": settings.app_name,
            "version": "0.4.0",
            "environment": settings.app_env,
            "status": "running",
            "docs_url": "/docs" if expose_docs else None,
            "health_url": "/api/health",
            "system_status_url": "/api/system/status",
        }

    return application


app = create_app()
