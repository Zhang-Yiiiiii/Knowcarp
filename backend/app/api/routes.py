"""HTTP route handlers for health checks, indexing, and chat requests."""

import json
from collections.abc import Iterator
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.agent.campus_agent import campus_agent
from app.config import settings
from app.models.schemas import (
    BuildIndexRequest,
    BuildIndexResponse,
    ChatRequest,
    ChatResponse,
    ChatStreamEvent,
    HotQuestionResponse,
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


@router.post("/chat/messages", response_model=ChatResponse)
def create_chat_message(request: ChatRequest) -> ChatResponse:
    """Create one assistant message for the incoming chat request.

    Args:
        request: Chat payload submitted by the client.

    Returns:
        The final assistant message with mode and retrieved sources.

    Raises:
        HTTPException: Raised when the request cannot be processed.
    """

    if request.stream:
        raise HTTPException(
            status_code=400,
            detail="流式输出请调用 /chat/messages/stream。",
        )

    try:
        return campus_agent.chat(request)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/chat/messages/stream")
def stream_chat_message(request: ChatRequest) -> StreamingResponse:
    """Stream one assistant message as Server-Sent Events."""

    stream_request = request.model_copy(update={"stream": True})
    return StreamingResponse(
        _serialize_chat_events(campus_agent.stream_chat(stream_request)),
        media_type="text/event-stream",
    )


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


def _serialize_chat_events(events: Iterator[ChatStreamEvent]) -> Iterator[str]:
    """Convert structured chat events into SSE payload chunks."""

    for event in events:
        payload = json.dumps(event.data, ensure_ascii=False)
        yield f"event: {event.event}\ndata: {payload}\n\n"
