"""Pydantic schemas for health and live system diagnostics."""

from datetime import datetime
from typing import Dict, Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Response for GET /api/health."""

    status: Literal["ok"]
    app_name: str
    environment: str
    timestamp: datetime


class ServiceStatusItem(BaseModel):
    """Status check entry for a single backend component or external service."""

    status: Literal["ok", "error", "unconfigured"]
    detail: str


class SystemStatusResponse(BaseModel):
    """Response for GET /api/system/status without exposing sensitive secrets."""

    overall_status: Literal["ok", "degraded"]
    app_name: str
    environment: str
    timestamp: datetime
    services: Dict[str, ServiceStatusItem] = Field(default_factory=dict)
