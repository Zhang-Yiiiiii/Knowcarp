"""Analytics and reporting endpoints."""

from fastapi import APIRouter, Depends, Query

from app.agent.campus_agent import CampusAgent
from app.api.dependencies import get_campus_agent
from app.models.schemas import HotQuestionResponse

router = APIRouter()


@router.get("/qa/hot-questions", response_model=HotQuestionResponse)
def hot_questions(
    limit: int = Query(default=10, ge=1, le=50),
    agent: CampusAgent = Depends(get_campus_agent),
) -> HotQuestionResponse:
    """Return the hottest questions collected from query logs."""

    return agent.hot_questions(limit=limit)
