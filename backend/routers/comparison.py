"""Competitor Comparison API router backed by MySQL, Hindsight Recall/Reflect, and Groq."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas.stage5e import ComparisonRequest, ComparisonResponse
from backend.security import rate_limit_public_ai, sanitize_public_error
from backend.services.comparison_service import ComparisonService
from backend.services.competitor_service import CompetitorNotFoundError
from backend.services.insights_service import IntelligenceSynthesisError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/comparison", tags=["Competitor Comparison"])


def get_comparison_service() -> ComparisonService:
    """Dependency provider for ComparisonService (overridable in automated tests)."""
    return ComparisonService()


@router.post(
    "",
    response_model=ComparisonResponse,
    dependencies=[Depends(rate_limit_public_ai)],
    summary="Compare two or more competitors across historical activity and strategic dimensions",
)
async def compare_competitors(
    payload: ComparisonRequest,
    db: Session = Depends(get_db),
    service: ComparisonService = Depends(get_comparison_service),
) -> ComparisonResponse:
    """Execute side-by-side comparison grounded in MySQL events, Hindsight memory, and Groq."""
    try:
        return await service.compare_competitors(
            db,
            competitor_ids=payload.competitor_ids,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
    except CompetitorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except IntelligenceSynthesisError as exc:
        logger.warning("Competitor comparison synthesis failed: %s", exc)
        safe_msg = sanitize_public_error(
            str(exc),
            fallback="Competitor comparison synthesis temporarily unavailable.",
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=safe_msg,
        ) from exc
