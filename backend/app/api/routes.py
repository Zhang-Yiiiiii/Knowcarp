"""HTTP route handlers for health checks, indexing, and QA requests."""

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from app.agent.campus_agent import campus_agent
from app.config import settings
from app.models.schemas import (
    BuildIndexRequest,
    BuildIndexResponse,
    HotQuestionResponse,
    QuestionRequest,
    QuestionResponse,
)
from app.services.index_service import index_service

router = APIRouter()


@router.get("/health")
def healthcheck() -> dict[str, str]:
    """Return a lightweight service health response."""

    return {"status": "ok", "environment": settings.app_env}


@router.post("/knowledge/build-index", response_model=BuildIndexResponse)
def build_index(request: BuildIndexRequest) -> BuildIndexResponse:
    """Build or rebuild the vector index from a source directory.

    Args:
        request: Request payload with the source directory and reset flag.

    Returns:
        The index build result, including document count and timestamp.

    Raises:
        HTTPException: Raised when the source directory is missing or invalid.
    """

    source_dir = Path(request.data_dir) if request.data_dir else settings.raw_data_dir

    try:
        return index_service.build_index_from_directory(
            source_dir,
            reset_index=request.reset_index,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/qa/ask", response_model=QuestionResponse)
def ask_question(request: QuestionRequest) -> QuestionResponse:
    """Answer a question through the campus agent.

    Args:
        request: Question payload submitted by the client.

    Returns:
        The final answer payload with mode and retrieved sources.

    Raises:
        HTTPException: Raised when the question cannot be processed.
    """

    try:
        return campus_agent.answer(request)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/qa/hot-questions", response_model=HotQuestionResponse)
def hot_questions(
    limit: int = Query(default=10, ge=1, le=50),
) -> HotQuestionResponse:
    """Return the hottest questions collected from query logs.

    Args:
        limit: Maximum number of ranked questions to include.

    Returns:
        A ranked list of questions aggregated from the query log.
    """

    return campus_agent.hot_questions(limit=limit)
