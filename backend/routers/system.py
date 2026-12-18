"""System diagnostics router verifying MySQL, Groq, Hindsight Cloud, and Collector."""

from datetime import datetime, timezone
from typing import Dict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ai_engine.groq_client import GroqService, _scrub_secret as _scrub_groq_secret
from ai_engine.hindsight_service import HindsightService, _scrub_secret as _scrub_hs_secret
from backend.config import get_settings, is_placeholder
from backend.database import check_session_connectivity, get_db
from backend.schemas.system import ServiceStatusItem, SystemStatusResponse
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
    db: Session = Depends(get_db),
    groq_service: GroqService = Depends(_get_groq_service),
    hindsight_service: HindsightService = Depends(_get_hindsight_service),
) -> SystemStatusResponse:
    """Safely check all core subsystems without exposing secrets or crashing on failure."""
    settings = get_settings()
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

    # 2. Groq check
    groq_secret = settings.groq_api_key.get_secret_value()
    if is_placeholder(groq_secret) and groq_service._api_key == groq_secret:
        services["groq"] = ServiceStatusItem(
            status="unconfigured",
            detail="GROQ_API_KEY is missing or still uses a template placeholder.",
        )
    else:
        try:
            res = await groq_service.check_connectivity()
            if res.get("ok"):
                services["groq"] = ServiceStatusItem(
                    status="ok",
                    detail=f"Connected to Groq API (model={res.get('model')}).",
                )
            else:
                services["groq"] = ServiceStatusItem(
                    status="error",
                    detail="Groq API returned an unexpected connectivity payload.",
                )
        except Exception as exc:
            services["groq"] = ServiceStatusItem(
                status="error",
                detail=_scrub_groq_secret(str(exc), groq_service._api_key),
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
                detail=_scrub_hs_secret(str(exc), hindsight_service._api_key),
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
    except Exception as exc:
        services["collector"] = ServiceStatusItem(
            status="error",
            detail=f"DataCollector unavailable: {exc}",
        )

    all_ok = all(item.status == "ok" for item in services.values())
    return SystemStatusResponse(
        overall_status="ok" if all_ok else "degraded",
        app_name=settings.app_name,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
        services=services,
    )
