"""FastAPI entry point and application factory for CompetitorIQ Stage 4 Backend Core."""

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from backend.config import get_settings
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
from backend.services.competitor_service import seed_default_competitors_if_empty
from backend.services.scheduler_service import MonitoringSchedulerService
from backend.services.settings_service import AppSettingsService, DEFAULT_APP_SETTINGS_PATH

logger = logging.getLogger(__name__)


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

        app.state.monitoring_scheduler = resolved_scheduler
        resolved_scheduler.start()
        try:
            yield
        finally:
            resolved_scheduler.shutdown()

    application = FastAPI(
        title=f"{settings.app_name} API",
        description=(
            "AI-powered Competitive Intelligence Platform connecting public source "
            "collection, Groq structured extraction, Hindsight Cloud persistent memory, "
            "and MySQL 8 persistence."
        ),
        version="0.4.0",
        lifespan=lifespan,
    )

    cors_origins = sorted(
        {
            settings.frontend_origin.rstrip("/"),
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        }
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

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
            "docs_url": "/docs",
            "health_url": "/api/health",
            "system_status_url": "/api/system/status",
        }

    return application


app = create_app()
