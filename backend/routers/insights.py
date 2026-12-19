"""AI Insights API router backed by MySQL events, Hindsight Recall/Reflect, and Groq."""

from datetime import datetime
from typing import Optional

import logging

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas.stage5e import InsightsAnalysisResponse, InsightsAnalyzeRequest
from backend.security import require_admin_key, sanitize_public_error
from backend.services.competitor_service import CompetitorNotFoundError
from backend.services.insights_service import InsightsService, IntelligenceSynthesisError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/insights", tags=["AI Insights"])


def get_insights_service() -> InsightsService:
    """Dependency provider for InsightsService (overridable in automated tests)."""
    return InsightsService()


@router.get(
    "",
    response_model=InsightsAnalysisResponse,
    summary="Get persisted strategic AI insights with optional filtering",
)
def get_insights(
    competitor_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None),
    confidence: Optional[str] = Query(default=None),
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    search: Optional[str] = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
) -> InsightsAnalysisResponse:
    """Filter the persisted AI Insights synthesis without re-running Groq or Hindsight."""
    try:
        return InsightsService.get_insights(
            db,
            competitor_id=competitor_id,
            category=category,
            confidence=confidence,
            start_date=start_date,
            end_date=end_date,
            search=search,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post(
    "/analyze",
    response_model=InsightsAnalysisResponse,
    dependencies=[Depends(require_admin_key)],
    summary="Synthesize evidence-grounded AI insights via Hindsight Recall/Reflect and Groq",
)
async def analyze_insights(
    payload: Optional[InsightsAnalyzeRequest] = Body(default=None),
    db: Session = Depends(get_db),
    service: InsightsService = Depends(get_insights_service),
) -> InsightsAnalysisResponse:
    """Run MySQL event scoping -> Hindsight Recall & Reflect -> Groq synthesis and persist."""
    req = payload or InsightsAnalyzeRequest()
    try:
        return await service.analyze_insights(
            db,
            competitor_id=req.competitor_id,
            start_date=req.start_date,
            end_date=req.end_date,
            focus_query=req.focus_query,
        )
    except CompetitorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except IntelligenceSynthesisError as exc:
        logger.warning("AI insights synthesis failed: %s", exc)
        safe_msg = sanitize_public_error(
            str(exc), fallback="AI insights synthesis temporarily unavailable."
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=safe_msg,
        ) from exc
