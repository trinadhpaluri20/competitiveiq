"""AI Intelligence Chat API router grounded in MySQL events, Hindsight memory, and Groq."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas.stage5f import ChatRequest, ChatResponse
from backend.security import rate_limit_public_ai, sanitize_public_error
from backend.services.chat_service import ChatService
from backend.services.competitor_service import CompetitorNotFoundError
from backend.services.insights_service import IntelligenceSynthesisError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["AI Intelligence Chat"])


def get_chat_service() -> ChatService:
    """Dependency provider for ChatService (overridable in tests)."""
    return ChatService()


@router.post(
    "",
    response_model=ChatResponse,
    dependencies=[Depends(rate_limit_public_ai)],
    summary="Ask an evidence-grounded competitive intelligence question",
)
async def ask_chat_question(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    service: ChatService = Depends(get_chat_service),
) -> ChatResponse:
    """Process a natural-language question using MySQL, Hindsight Recall/Reflect, and Groq."""
    try:
        return await service.ask_question(
            db,
            question=payload.question,
            competitor_ids=payload.competitor_ids,
            start_date=payload.start_date,
            end_date=payload.end_date,
            conversation_history=payload.conversation_history,
        )
    except CompetitorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except IntelligenceSynthesisError as exc:
        logger.warning("AI Chat synthesis failed: %s", exc)
        safe_msg = sanitize_public_error(
            str(exc), fallback="AI Chat synthesis temporarily unavailable."
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=safe_msg,
        ) from exc
