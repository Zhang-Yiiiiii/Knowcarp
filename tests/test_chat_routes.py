"""Tests for chat HTTP routes."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.api.dependencies import get_campus_agent
from app.config import settings
from app.main import create_app
from app.models.schemas import (
    ChatResponse,
    ChatResponseMessage,
    ChatStreamEvent,
    ConversationListResponse,
    ConversationMessage,
    ConversationMessagesResponse,
    ConversationSummary,
)


class _FakeCampusAgent:
    """Minimal fake agent used by route tests."""

    def chat(self, request) -> ChatResponse:
        return ChatResponse(
            conversation_id=request.conversation_id or "conv-route-1",
            message=ChatResponseMessage(
                message_id="msg-asst-1",
                role="assistant",
                content="图书馆借阅区开放到 22:00。",
                created_at="2026-05-20T00:00:00Z",
                parent_message_id=request.message.message_id or "msg-user-1",
            ),
            mode="rag+llm",
            knowledge_base_id="campus_knowledge",
            sources=[],
            finish_reason="stop",
        )

    def stream_chat(self, request):
        yield ChatStreamEvent(
            event="conversation.started",
            data={
                "conversation_id": request.conversation_id or "conv-route-1",
                "user_message_id": request.message.message_id or "msg-user-1",
                "assistant_message_id": "msg-asst-1",
                "knowledge_base_id": "campus_knowledge",
                "mode": "rag+llm",
            },
        )
        yield ChatStreamEvent(
            event="message.status",
            data={
                "conversation_id": request.conversation_id or "conv-route-1",
                "message_id": "msg-asst-1",
                "phase": "retrieving",
                "label": "正在检索知识库",
            },
        )
        yield ChatStreamEvent(
            event="message.delta",
            data={
                "conversation_id": request.conversation_id or "conv-route-1",
                "message_id": "msg-asst-1",
                "delta": "图书馆借阅区开放到 22:00。",
            },
        )
        yield ChatStreamEvent(
            event="message.completed",
            data={
                "conversation_id": request.conversation_id or "conv-route-1",
                "message": {
                    "message_id": "msg-asst-1",
                    "role": "assistant",
                    "content": "图书馆借阅区开放到 22:00。",
                    "created_at": "2026-05-20T00:00:00Z",
                    "parent_message_id": request.message.message_id or "msg-user-1",
                },
                "mode": "rag+llm",
                "knowledge_base_id": "campus_knowledge",
                "sources": [],
                "finish_reason": "stop",
            },
        )

    def hot_questions(self, limit: int = 10):
        del limit
        return {"items": []}

    def list_conversations(self, limit: int = 20, user_id: str | None = None):
        del limit, user_id
        return ConversationListResponse(
            items=[
                ConversationSummary(
                    conversation_id="conv-route-1",
                    user_id="user-route-1",
                    knowledge_base_id="campus_knowledge",
                    title="图书馆几点关门？",
                    created_at="2026-05-20T00:00:00Z",
                    updated_at="2026-05-20T00:01:00Z",
                    last_message_at="2026-05-20T00:01:00Z",
                    last_message_preview="图书馆借阅区开放到 22:00。",
                    message_count=2,
                )
            ]
        )

    def get_conversation_messages(self, conversation_id: str):
        if conversation_id != "conv-route-1":
            raise RuntimeError(f"会话 {conversation_id} 不存在。")

        return ConversationMessagesResponse(
            conversation_id="conv-route-1",
            user_id="user-route-1",
            knowledge_base_id="campus_knowledge",
            title="图书馆几点关门？",
            created_at="2026-05-20T00:00:00Z",
            updated_at="2026-05-20T00:01:00Z",
            messages=[
                ConversationMessage(
                    message_id="msg-user-1",
                    role="user",
                    content="图书馆几点关门？",
                    created_at="2026-05-20T00:00:00Z",
                ),
                ConversationMessage(
                    message_id="msg-asst-1",
                    role="assistant",
                    content="图书馆借阅区开放到 22:00。",
                    created_at="2026-05-20T00:00:01Z",
                    parent_message_id="msg-user-1",
                    mode="rag+llm",
                    sources=[],
                ),
            ],
        )


def _build_client() -> TestClient:
    app = create_app()
    app.dependency_overrides[get_campus_agent] = lambda: _FakeCampusAgent()
    return TestClient(app)


def test_create_chat_message_route() -> None:
    """Return the assistant message payload from the sync chat endpoint."""

    client = _build_client()

    response = client.post(
        "/chat/messages",
        json={
            "conversation_id": "conv-route-1",
            "message": {"message_id": "msg-user-1", "content": "图书馆几点关门？"},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["conversation_id"] == "conv-route-1"
    assert payload["message"]["role"] == "assistant"
    assert payload["message"]["content"] == "图书馆借阅区开放到 22:00。"


def test_stream_chat_message_route() -> None:
    """Serialize chat events as SSE chunks for the stream endpoint."""

    client = _build_client()

    with client.stream(
        "POST",
        "/chat/messages/stream",
        json={
            "conversation_id": "conv-route-1",
            "message": {"message_id": "msg-user-1", "content": "图书馆几点关门？"},
        },
    ) as response:
        body = b"".join(response.iter_bytes()).decode("utf-8")

    assert response.status_code == 200
    assert "event: conversation.started" in body
    assert "event: message.status" in body
    assert "event: message.delta" in body
    assert "event: message.completed" in body
    assert '"conversation_id": "conv-route-1"' in body


def test_list_chat_conversations_route() -> None:
    """Return persisted conversation summaries for the frontend."""

    client = _build_client()

    response = client.get(
        "/chat/conversations",
        params={"user_id": "user-route-1", "limit": 5},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][0]["conversation_id"] == "conv-route-1"
    assert payload["items"][0]["message_count"] == 2


def test_get_chat_conversation_messages_route() -> None:
    """Return persisted message history for one conversation."""

    client = _build_client()

    response = client.get("/chat/conversations/conv-route-1/messages")

    assert response.status_code == 200
    payload = response.json()
    assert payload["conversation_id"] == "conv-route-1"
    assert payload["messages"][0]["role"] == "user"
    assert payload["messages"][1]["role"] == "assistant"


def test_cors_preflight_allows_configured_frontend_origin() -> None:
    """Answer CORS preflight requests for the configured frontend origin."""

    client = _build_client()
    origin = settings.cors_origins[0]

    response = client.options(
        "/chat/messages",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_stream_chat_sets_anti_buffering_headers() -> None:
    """Set anti-buffering headers so SSE survives reverse proxies like Nginx."""

    client = _build_client()

    with client.stream(
        "POST",
        "/chat/messages/stream",
        json={
            "conversation_id": "conv-route-1",
            "message": {"message_id": "msg-user-1", "content": "图书馆几点关门？"},
        },
    ) as response:
        response.read()

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
