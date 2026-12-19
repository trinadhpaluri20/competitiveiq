"""Competitive Intelligence Reports & PDF export router backed by MySQL `reports`."""

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas.stage5f import (
    ReportDeleteResponse,
    ReportDetailOut,
    ReportGenerateRequest,
    ReportListResponse,
)
from backend.security import rate_limit_pdf_export, require_admin_key, sanitize_public_error
from backend.services.competitor_service import CompetitorNotFoundError
from backend.services.insights_service import IntelligenceSynthesisError
from backend.services.pdf_export_service import generate_report_pdf_bytes
from backend.services.reports_service import (
    ProtectedReportError,
    ReportNotFoundError,
    ReportsService,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/reports", tags=["Reports"])


def get_reports_service() -> ReportsService:
    """Dependency provider for ReportsService (overridable in tests)."""
    return ReportsService()


@router.get(
    "",
    response_model=ReportListResponse,
    summary="List saved competitive intelligence reports (excluding AI Insights snapshots)",
)
def list_reports(
    report_type: Optional[str] = Query(default=None),
    competitor_id: Optional[int] = Query(default=None, ge=1),
    search: Optional[str] = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ReportListResponse:
    """Return user-generated saved reports ordered newest first."""
    return ReportsService.list_reports(
        db,
        report_type=report_type,
        competitor_id=competitor_id,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/generate",
    response_model=ReportDetailOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_key)],
    summary="Generate and persist a structured intelligence report from MySQL and Hindsight",
)
async def generate_report(
    payload: ReportGenerateRequest,
    db: Session = Depends(get_db),
    service: ReportsService = Depends(get_reports_service),
) -> ReportDetailOut:
    """Collect MySQL evidence, query Hindsight Recall/Reflect, synthesize with Groq, and save."""
    try:
        return await service.generate_report(
            db,
            report_type=payload.report_type,
            competitor_ids=payload.competitor_ids,
            start_date=payload.start_date,
            end_date=payload.end_date,
            title=payload.title,
        )
    except CompetitorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except IntelligenceSynthesisError as exc:
        logger.warning("Report synthesis failed: %s", exc)
        safe_msg = sanitize_public_error(
            str(exc), fallback="Report synthesis temporarily unavailable."
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=safe_msg,
        ) from exc


@router.get(
    "/{report_id}",
    response_model=ReportDetailOut,
    summary="Fetch full saved intelligence report details",
)
def get_report(
    report_id: int = Path(..., ge=1),
    db: Session = Depends(get_db),
) -> ReportDetailOut:
    """Retrieve one persisted report by ID (excluding protected insights snapshots)."""
    try:
        return ReportsService.get_report(db, report_id=report_id)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete(
    "/{report_id}",
    response_model=ReportDeleteResponse,
    dependencies=[Depends(require_admin_key)],
    summary="Delete a saved user report without deleting historical events or AI Insights snapshots",
)
def delete_report(
    report_id: int = Path(..., ge=1),
    db: Session = Depends(get_db),
) -> ReportDeleteResponse:
    """Delete one saved report while protecting AI Insights snapshots."""
    try:
        return ReportsService.delete_report(db, report_id=report_id)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ProtectedReportError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get(
    "/{report_id}/pdf",
    dependencies=[Depends(rate_limit_pdf_export)],
    summary="Download a formatted PDF export for a saved intelligence report",
)
async def download_report_pdf(
    report_id: int = Path(..., ge=1),
    db: Session = Depends(get_db),
) -> Response:
    """Render and stream the requested saved report as a downloadable PDF document."""
    try:
        report = ReportsService.get_report(db, report_id=report_id)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    pdf_bytes = await asyncio.to_thread(generate_report_pdf_bytes, report)
    filename = f"competitoriq-report-{report.id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Report-Id": str(report.id),
        },
    )
