"""Tests for chat HTTP routes."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.main import create_app
from app.models.schemas import (
    ChatResponse,
    ChatResponseMessage,
    ChatStreamEvent,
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


def test_create_chat_message_route(monkeypatch) -> None:
    """Return the assistant message payload from the sync chat endpoint."""

    import app.api.routes as routes

    monkeypatch.setattr(routes, "campus_agent", _FakeCampusAgent())
    client = TestClient(create_app())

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


def test_stream_chat_message_route(monkeypatch) -> None:
    """Serialize chat events as SSE chunks for the stream endpoint."""

    import app.api.routes as routes

    monkeypatch.setattr(routes, "campus_agent", _FakeCampusAgent())
    client = TestClient(create_app())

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
    assert "event: message.delta" in body
    assert "event: message.completed" in body
    assert '"conversation_id": "conv-route-1"' in body