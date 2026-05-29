"""Chat message, conversation, and streaming endpoints."""

import json
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse

from app.agent.campus_agent import CampusAgent
from app.api.dependencies import get_campus_agent
from app.models.schemas import (
    ChatRequest,
    ChatResponse,
    ChatStreamEvent,
    ConversationListResponse,
    ConversationMessagesResponse,
)

router = APIRouter()


@router.post("/chat/messages", response_model=ChatResponse)
def create_chat_message(
    request: ChatRequest,
    agent: CampusAgent = Depends(get_campus_agent),
) -> ChatResponse:
    """Create one assistant message for the incoming chat request."""

    if request.stream:
        raise HTTPException(
            status_code=400,
            detail="流式输出请调用 /chat/messages/stream。",
        )

    try:
        return agent.chat(request)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/chat/messages/stream")
def stream_chat_message(
    request: ChatRequest,
    agent: CampusAgent = Depends(get_campus_agent),
) -> StreamingResponse:
    """Stream one assistant message as Server-Sent Events."""

    stream_request = request.model_copy(update={"stream": True})
    return StreamingResponse(
        _serialize_chat_events(agent.stream_chat(stream_request)),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/chat/conversations", response_model=ConversationListResponse)
def list_chat_conversations(
    user_id: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=20, ge=1, le=100),
    q: str | None = Query(default=None, max_length=200),
    agent: CampusAgent = Depends(get_campus_agent),
) -> ConversationListResponse:
    """Return persisted conversation summaries for the frontend."""

    return agent.list_conversations(limit=limit, user_id=user_id, query=q)


@router.get(
    "/chat/conversations/{conversation_id}/messages",
    response_model=ConversationMessagesResponse,
)
def get_chat_conversation_messages(
    conversation_id: str,
    user_id: str | None = Query(default=None, max_length=100),
    agent: CampusAgent = Depends(get_campus_agent),
) -> ConversationMessagesResponse:
    """Return one conversation and its full persisted message history."""

    try:
        return agent.get_conversation_messages(conversation_id, user_id=user_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete(
    "/chat/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_chat_conversation(
    conversation_id: str,
    user_id: str | None = Query(default=None, max_length=100),
    agent: CampusAgent = Depends(get_campus_agent),
) -> Response:
    """Delete one persisted conversation owned by the current user."""

    try:
        agent.delete_conversation(conversation_id, user_id=user_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _serialize_chat_events(events: Iterator[ChatStreamEvent]) -> Iterator[str]:
    """Convert structured chat events into SSE payload chunks."""

    for event in events:
        payload = json.dumps(event.data, ensure_ascii=False)
        yield f"event: {event.event}\ndata: {payload}\n\n"
