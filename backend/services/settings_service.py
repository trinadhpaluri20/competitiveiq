"""Persistent application settings management & subsystem status inspection (no secrets)."""

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.groq_client import GroqService, _scrub_secret as _scrub_groq_secret
from ai_engine.hindsight_service import HindsightService, _scrub_secret as _scrub_hs_secret
from backend.config import BACKEND_DIR, get_settings, is_placeholder
from backend.models import CompetitorEvent
from backend.schemas.stage5f import (
    AiSettingsOut,
    AppPreferences,
    GeneralSettingsOut,
    HindsightSettingsOut,
    MonitoringSettingsOut,
    SettingsResponse,
    SettingsUpdateRequest,
)
from backend.security import AppRateLimitState, sanitize_public_error
from backend.services.intelligence_service import ensure_utc
from backend.services.monitoring_service import MonitoringService
from backend.services.scheduler_service import MONITORING_JOB_ID, MonitoringSchedulerService

logger = logging.getLogger(__name__)

DEFAULT_APP_SETTINGS_PATH = BACKEND_DIR / "app_settings.json"


class AppSettingsService:
    """Manages non-secret preferences in a lightweight JSON file plus live scheduler syncing."""

    @staticmethod
    def _default_preferences() -> AppPreferences:
        settings = get_settings()
        return AppPreferences(
            app_name=settings.app_name,
            date_format="medium",
            default_dashboard_date_range="30d",
            timezone="local",
            monitoring_enabled=settings.monitoring_enabled,
            monitoring_interval_minutes=settings.monitoring_interval_minutes,
            monitoring_max_items_to_extract=settings.monitoring_max_items_to_extract,
            chat_reflect_enabled=True,
        )

    @classmethod
    def load_preferences(
        cls,
        settings_path: Optional[Path] = None,
    ) -> tuple[AppPreferences, Optional[datetime]]:
        """Load persisted preferences cleanly, falling back to Settings env defaults."""
        target_path = settings_path or DEFAULT_APP_SETTINGS_PATH
        defaults = cls._default_preferences()
        if not target_path.exists():
            return defaults, None

        try:
            raw = json.loads(target_path.read_text(encoding="utf-8"))
            updated_raw = raw.get("_persisted_at")
            persisted_at = None
            if isinstance(updated_raw, str) and updated_raw.strip():
                try:
                    persisted_at = ensure_utc(datetime.fromisoformat(updated_raw))
                except ValueError:
                    persisted_at = None
            clean_fields = {k: v for k, v in raw.items() if k != "_persisted_at"}
            merged = {**defaults.model_dump(), **clean_fields}
            return AppPreferences.model_validate(merged), persisted_at
        except Exception as exc:
            logger.warning("Failed to read %s (%s); using configured defaults.", target_path, exc)
            return defaults, None

    @classmethod
    def save_preferences(
        cls,
        updates: SettingsUpdateRequest,
        *,
        scheduler: Optional[MonitoringSchedulerService] = None,
        settings_path: Optional[Path] = None,
    ) -> tuple[AppPreferences, datetime]:
        """Validate, persist preferences cleanly, and synchronize live APScheduler state."""
        target_path = settings_path or DEFAULT_APP_SETTINGS_PATH
        current, _ = cls.load_preferences(settings_path=target_path)

        patch = updates.model_dump(exclude_none=True)
        merged = {**current.model_dump(), **patch}
        validated = AppPreferences.model_validate(merged)

        # Synchronize the single APScheduler instance before saving disk state so validation failures abort cleanly.
        if scheduler is not None and (
            "monitoring_enabled" in patch or "monitoring_interval_minutes" in patch
        ):
            scheduler.update_configuration(
                enabled=validated.monitoring_enabled,
                interval_minutes=validated.monitoring_interval_minutes,
            )

        now_utc = datetime.now(timezone.utc)
        disk_payload = {
            **validated.model_dump(),
            "_persisted_at": now_utc.isoformat(),
        }
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(json.dumps(disk_payload, indent=2), encoding="utf-8")
        return validated, now_utc

    @classmethod
    def get_effective_max_items_to_extract(
        cls,
        explicit_override: Optional[int] = None,
        settings_path: Optional[Path] = None,
    ) -> int:
        """Return runtime max_items_to_extract respecting persisted Settings updates."""
        if explicit_override is not None:
            return int(explicit_override)
        target_path = settings_path or DEFAULT_APP_SETTINGS_PATH
        if target_path.exists():
            prefs, _ = cls.load_preferences(settings_path=target_path)
            return prefs.monitoring_max_items_to_extract
        return get_settings().monitoring_max_items_to_extract

    @classmethod
    async def get_settings_response(
        cls,
        db: Session,
        *,
        scheduler: Optional[MonitoringSchedulerService] = None,
        hindsight_service: Optional[HindsightService] = None,
        groq_service: Optional[GroqService] = None,
        settings_path: Optional[Path] = None,
        check_live_providers: bool = True,
        rate_limit_state: Optional[AppRateLimitState] = None,
        groq_cache_key: Any = None,
        hindsight_cache_key: Any = None,
    ) -> SettingsResponse:
        """Assemble full safe Settings view with live scheduler, DB, Groq, and Hindsight telemetry."""
        env_settings = get_settings()
        prefs, persisted_at = cls.load_preferences(settings_path=settings_path)

        sched_status = scheduler.get_status() if scheduler is not None else None
        mon_status = MonitoringService.get_monitoring_status(db, scheduler_status=sched_status)

        effective_enabled = (
            sched_status.enabled if sched_status is not None else prefs.monitoring_enabled
        )
        effective_interval = (
            sched_status.interval_minutes
            if sched_status is not None
            else prefs.monitoring_interval_minutes
        )

        # AI provider safe configuration & cached connectivity check
        cache_ttl = env_settings.system_status_cache_seconds
        groq_secret = env_settings.groq_api_key.get_secret_value()
        groq_configured = not is_placeholder(groq_secret)
        groq_status = "unconfigured"
        groq_detail = "GROQ_API_KEY is not configured."
        if groq_configured or groq_service is not None:
            if not check_live_providers:
                groq_status = "ok"
                groq_detail = f"Configured (model={env_settings.groq_model})."
            else:
                cached_groq: Optional[Tuple[str, str]] = None
                if rate_limit_state is not None and cache_ttl > 0:
                    now_m = time.monotonic()
                    with rate_limit_state.provider_probe_lock:
                        g_entry = rate_limit_state.groq_probe_cache
                        if (
                            g_entry is not None
                            and (now_m - g_entry[0]) < cache_ttl
                            and g_entry[1] == groq_cache_key
                        ):
                            cached_groq = g_entry[2]

                if cached_groq is not None:
                    groq_status, groq_detail = cached_groq
                else:
                    g_svc = groq_service or GroqService()
                    try:
                        res = await g_svc.check_connectivity()
                        if res.get("ok"):
                            groq_status = "ok"
                            groq_detail = f"Connected to Groq API (model={res.get('model')})."
                        else:
                            groq_status = "error"
                            groq_detail = "Groq API returned unexpected status."
                    except Exception as exc:
                        groq_status = "error"
                        groq_detail = sanitize_public_error(
                            _scrub_groq_secret(str(exc), g_svc._api_key),
                            fallback="Groq API check failed.",
                            secrets=(g_svc._api_key,),
                        )
                    if rate_limit_state is not None and cache_ttl > 0:
                        with rate_limit_state.provider_probe_lock:
                            rate_limit_state.groq_probe_cache = (
                                time.monotonic(),
                                groq_cache_key,
                                (groq_status, groq_detail),
                            )

        # Hindsight Cloud inventory vs MySQL retention provenance
        hs_secret = env_settings.hindsight_api_key.get_secret_value()
        hs_configured = not is_placeholder(hs_secret)
        mysql_retained = int(
            db.scalar(
                select(func.count(CompetitorEvent.id)).where(
                    CompetitorEvent.hindsight_status == "retained"
                )
            )
            or 0
        )
        mysql_dedup = int(
            db.scalar(
                select(func.count(CompetitorEvent.id)).where(
                    CompetitorEvent.hindsight_status == "skipped_duplicate"
                )
            )
            or 0
        )
        mysql_failed = int(
            db.scalar(
                select(func.count(CompetitorEvent.id)).where(
                    CompetitorEvent.hindsight_status == "failed"
                )
            )
            or 0
        )
        last_retained_at = ensure_utc(
            db.scalar(select(func.max(CompetitorEvent.hindsight_retained_at)))
        )

        hs_svc = hindsight_service or HindsightService()
        if not hs_configured and hindsight_service is None:
            hs_out = HindsightSettingsOut(
                connected=False,
                status="unconfigured",
                base_url=env_settings.hindsight_base_url,
                bank_id=env_settings.hindsight_bank_id,
                hindsight_api_key_configured=False,
                sdk_version="unknown",
                api_version=None,
                recall_available=False,
                reflect_available=False,
                mysql_retained_events=mysql_retained,
                mysql_deduplicated_events=mysql_dedup,
                mysql_failed_retentions=mysql_failed,
                last_retained_at=last_retained_at,
                detail="HINDSIGHT_API_KEY is missing or placeholder.",
            )
        else:
            cached_inv: Optional[dict] = None
            if rate_limit_state is not None and cache_ttl > 0:
                now_m = time.monotonic()
                with rate_limit_state.provider_probe_lock:
                    h_entry = rate_limit_state.hindsight_inventory_cache
                    if (
                        h_entry is not None
                        and (now_m - h_entry[0]) < cache_ttl
                        and h_entry[1] == hindsight_cache_key
                    ):
                        cached_inv = h_entry[2]

            if cached_inv is not None:
                inv = cached_inv
            else:
                inv = await hs_svc.get_bank_inventory(bank_id=env_settings.hindsight_bank_id)
                if rate_limit_state is not None and cache_ttl > 0:
                    with rate_limit_state.provider_probe_lock:
                        rate_limit_state.hindsight_inventory_cache = (
                            time.monotonic(),
                            hindsight_cache_key,
                            inv,
                        )
            hs_connected = bool(inv.get("connected"))
            hs_err = inv.get("error")
            hs_detail = (
                f"Connected to Hindsight Cloud v{inv.get('api_version')} (bank={inv.get('bank_id')})."
                if hs_connected
                else sanitize_public_error(
                    _scrub_hs_secret(str(hs_err or "Hindsight Cloud unreachable."), hs_svc._api_key),
                    fallback="Hindsight Cloud unreachable.",
                    secrets=(hs_svc._api_key,),
                )
            )
            hs_out = HindsightSettingsOut(
                connected=hs_connected,
                status="ok" if hs_connected else "error",
                base_url=inv.get("base_url", env_settings.hindsight_base_url),
                bank_id=inv.get("bank_id", env_settings.hindsight_bank_id),
                hindsight_api_key_configured=hs_configured or bool(hindsight_service),
                sdk_version=str(inv.get("sdk_version") or "unknown"),
                api_version=inv.get("api_version"),
                recall_available=hs_connected,
                reflect_available=hs_connected,
                bank_documents_count=inv.get("documents_total"),
                bank_documents_is_estimate=inv.get("documents_total_is_estimate"),
                bank_memories_count=inv.get("memories_total"),
                mysql_retained_events=mysql_retained,
                mysql_deduplicated_events=mysql_dedup,
                mysql_failed_retentions=mysql_failed,
                last_retained_at=last_retained_at,
                detail=hs_detail,
            )

        return SettingsResponse(
            general=GeneralSettingsOut(
                app_name=prefs.app_name,
                environment=env_settings.app_env,
                date_format=prefs.date_format,
                default_dashboard_date_range=prefs.default_dashboard_date_range,
                timezone=prefs.timezone,
                default_monitoring_interval_display=f"Every {effective_interval} minutes",
            ),
            monitoring=MonitoringSettingsOut(
                enabled=effective_enabled,
                interval_minutes=effective_interval,
                max_items_to_extract=prefs.monitoring_max_items_to_extract,
                scheduler_running=bool(sched_status.running) if sched_status else False,
                scheduler_job_id=sched_status.job_id if sched_status else MONITORING_JOB_ID,
                execution_mode=sched_status.execution_mode if sched_status else "single_worker",
                last_run_at=mon_status.last_run_at,
                next_scheduled_run_at=sched_status.next_scheduled_run_at if sched_status else None,
                last_scheduled_status=sched_status.last_scheduled_status if sched_status else None,
                last_execution_result=mon_status.last_execution_result,
                monitoring_status=mon_status.status,
                source_count=mon_status.total_sources,
                active_source_count=mon_status.active_sources,
                pending_processing_count=mon_status.pending_announcements_count,
                failed_processing_count=mon_status.failed_extractions_count,
            ),
            ai=AiSettingsOut(
                groq_model=env_settings.groq_model,
                groq_api_key_configured=groq_configured,
                provider_status=groq_status,  # type: ignore[arg-type]
                provider_detail=groq_detail,
                min_request_interval_seconds=env_settings.groq_min_request_interval_seconds,
                max_retries=env_settings.groq_max_retries,
                extraction_max_tokens=env_settings.groq_extraction_max_tokens,
                chat_reflect_enabled=prefs.chat_reflect_enabled,
            ),
            hindsight=hs_out,
            settings_persisted_at=persisted_at,
        )
