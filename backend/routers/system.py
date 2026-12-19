"""System diagnostics router verifying MySQL, Groq, Hindsight Cloud, and Collector."""

import time
from datetime import datetime, timezone
from typing import Dict

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ai_engine.groq_client import GroqService, _scrub_secret as _scrub_groq_secret
from ai_engine.hindsight_service import HindsightService, _scrub_secret as _scrub_hs_secret
from backend.config import get_settings, is_placeholder
from backend.database import check_session_connectivity, get_db
from backend.schemas.system import ServiceStatusItem, SystemStatusResponse
from backend.security import get_rate_limit_state, sanitize_public_error
from data_collector.sources import get_default_competitor_sources

router = APIRouter(prefix="/api/system", tags=["System"])


def _get_groq_service() -> GroqService:
    return GroqService()


def _get_hindsight_service() -> HindsightService:
    return HindsightService()


@router.get(
    "/status",
    response_model=SystemStatusResponse,
    summary="Check live backend, MySQL, Groq, Hindsight Cloud, and collector status",
)
async def get_system_status(
    request: Request,
    db: Session = Depends(get_db),
    groq_service: GroqService = Depends(_get_groq_service),
    hindsight_service: HindsightService = Depends(_get_hindsight_service),
) -> SystemStatusResponse:
    """Safely check all core subsystems without exposing secrets or crashing on failure."""
    settings = get_settings()
    has_test_overrides = (
        _get_groq_service in request.app.dependency_overrides
        or _get_hindsight_service in request.app.dependency_overrides
    )
    cache_ttl = settings.system_status_cache_seconds
    rl_state = get_rate_limit_state(request)

    if cache_ttl > 0 and not has_test_overrides:
        now_m = time.monotonic()
        with rl_state.system_status_cache_lock:
            cached = rl_state.system_status_cache
            if cached is not None and (now_m - cached[0]) < cache_ttl:
                return cached[1]

    services: Dict[str, ServiceStatusItem] = {}

    services["backend"] = ServiceStatusItem(
        status="ok",
        detail=f"FastAPI {settings.app_name} running ({settings.app_env}).",
    )

    # 1. MySQL check using active session
    db_ok, db_detail = check_session_connectivity(db)
    services["mysql"] = ServiceStatusItem(
        status="ok" if db_ok else "error",
        detail=db_detail,
    )

    # 2. Groq check (sharing process probe cache with GET /api/settings when un-overridden)
    groq_secret = settings.groq_api_key.get_secret_value()
    if is_placeholder(groq_secret) and groq_service._api_key == groq_secret:
        services["groq"] = ServiceStatusItem(
            status="unconfigured",
            detail="GROQ_API_KEY is missing or still uses a template placeholder.",
        )
    else:
        groq_cache_key = (
            id(groq_service)
            if _get_groq_service in request.app.dependency_overrides
            else None
        )
        cached_g = None
        if cache_ttl > 0:
            now_g = time.monotonic()
            with rl_state.provider_probe_lock:
                g_entry = rl_state.groq_probe_cache
                if (
                    g_entry is not None
                    and (now_g - g_entry[0]) < cache_ttl
                    and g_entry[1] == groq_cache_key
                ):
                    cached_g = g_entry[2]

        if cached_g is not None:
            services["groq"] = ServiceStatusItem(status=cached_g[0], detail=cached_g[1])  # type: ignore[arg-type]
        else:
            try:
                res = await groq_service.check_connectivity()
                if res.get("ok"):
                    g_status, g_detail = (
                        "ok",
                        f"Connected to Groq API (model={res.get('model')}).",
                    )
                else:
                    g_status, g_detail = (
                        "error",
                        "Groq API returned an unexpected connectivity payload.",
                    )
            except Exception as exc:
                g_status = "error"
                g_detail = sanitize_public_error(
                    _scrub_groq_secret(str(exc), groq_service._api_key),
                    fallback="Groq API check failed.",
                    secrets=(groq_service._api_key,),
                )
            services["groq"] = ServiceStatusItem(status=g_status, detail=g_detail)  # type: ignore[arg-type]
            if cache_ttl > 0:
                with rl_state.provider_probe_lock:
                    rl_state.groq_probe_cache = (
                        time.monotonic(),
                        groq_cache_key,
                        (g_status, g_detail),
                    )

    # 3. Hindsight Cloud check
    hs_secret = settings.hindsight_api_key.get_secret_value()
    if is_placeholder(hs_secret) and hindsight_service._api_key == hs_secret:
        services["hindsight"] = ServiceStatusItem(
            status="unconfigured",
            detail="HINDSIGHT_API_KEY is missing or still uses a template placeholder.",
        )
    else:
        try:
            ver = await hindsight_service.get_version()
            services["hindsight"] = ServiceStatusItem(
                status="ok",
                detail=(
                    f"Connected to Hindsight Cloud v{ver.api_version} "
                    f"({hindsight_service.base_url}, bank={hindsight_service.default_bank_id})."
                ),
            )
        except Exception as exc:
            services["hindsight"] = ServiceStatusItem(
                status="error",
                detail=sanitize_public_error(
                    _scrub_hs_secret(str(exc), hindsight_service._api_key),
                    fallback="Hindsight Cloud connectivity check failed.",
                    secrets=(hindsight_service._api_key,),
                ),
            )

    # 4. Collector availability check
    try:
        defaults = get_default_competitor_sources()
        competitor_cnt = len({s.competitor_name for s in defaults})
        services["collector"] = ServiceStatusItem(
            status="ok",
            detail=(
                f"DataCollector ready ({len(defaults)} default sources across "
                f"{competitor_cnt} AI competitors)."
            ),
        )
    except Exception:
        services["collector"] = ServiceStatusItem(
            status="error",
            detail="DataCollector configuration unavailable.",
        )

    all_ok = all(item.status == "ok" for item in services.values())
    response = SystemStatusResponse(
        overall_status="ok" if all_ok else "degraded",
        app_name=settings.app_name,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
        services=services,
    )
    if cache_ttl > 0 and not has_test_overrides:
        with rl_state.system_status_cache_lock:
            rl_state.system_status_cache = (time.monotonic(), response)
    return response
