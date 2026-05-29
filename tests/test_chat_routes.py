"""Tests for chat HTTP routes."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.api.dependencies import get_attachment_service, get_campus_agent
from app.config import settings
from app.config import Settings
from app.main import create_app
from app.models.schemas import (
    ChatAttachment,
    ChatResponse,
    ChatResponseMessage,
    ChatStreamEvent,
    ConversationListResponse,
    ConversationMessage,
    ConversationMessagesResponse,
    ConversationSummary,
)
from app.persistence.attachment_store import AttachmentStore
from app.services.attachment_service import AttachmentService
from app.services.attachment_service import StoredAttachmentFile


class _FakeCampusAgent:
    """Minimal fake agent used by route tests."""

    def __init__(self) -> None:
        self.list_calls: list[tuple[str | None, int, str | None]] = []
        self.message_calls: list[tuple[str, str | None]] = []
        self.delete_calls: list[tuple[str, str | None]] = []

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

    def list_conversations(
        self,
        limit: int = 20,
        user_id: str | None = None,
        query: str | None = None,
    ):
        self.list_calls.append((user_id, limit, query))
        items = [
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
        if query:
            items = [
                item
                for item in items
                if query in item.title or query in item.last_message_preview
            ]
        return ConversationListResponse(items=items)

    def get_conversation_messages(
        self,
        conversation_id: str,
        user_id: str | None = None,
    ):
        self.message_calls.append((conversation_id, user_id))
        if conversation_id != "conv-route-1" or user_id == "other-user":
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

    def delete_conversation(
        self,
        conversation_id: str,
        user_id: str | None = None,
    ) -> None:
        self.delete_calls.append((conversation_id, user_id))
        if conversation_id != "conv-route-1" or user_id == "other-user":
            raise RuntimeError(f"会话 {conversation_id} 不存在。")


def _build_client() -> tuple[TestClient, _FakeCampusAgent]:
    app = create_app()
    fake_agent = _FakeCampusAgent()
    app.dependency_overrides[get_campus_agent] = lambda: fake_agent
    return TestClient(app), fake_agent


def test_create_chat_message_route() -> None:
    """Return the assistant message payload from the sync chat endpoint."""

    client, _ = _build_client()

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

    client, _ = _build_client()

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


def test_upload_chat_attachments_route() -> None:
    """Accept multipart uploads and return attachment metadata."""

    class _FakeAttachmentService:
        def __init__(self) -> None:
            self.calls: list[tuple[str | None, list[str]]] = []

        def upload_files(self, files, *, user_id: str | None):
            self.calls.append((user_id, [file.file_name for file in files]))
            return [
                ChatAttachment(
                    attachment_id="att-1",
                    kind="text",
                    mime_type="text/plain",
                    file_name="guide.txt",
                    file_size=12,
                    summary="测试附件内容",
                    extracted_text="测试附件内容",
                    created_at="2026-05-20T00:00:00Z",
                )
            ]

    app = create_app()
    fake_attachment_service = _FakeAttachmentService()
    app.dependency_overrides[get_campus_agent] = lambda: _FakeCampusAgent()
    app.dependency_overrides[get_attachment_service] = lambda: fake_attachment_service
    client = TestClient(app)

    response = client.post(
        "/chat/attachments",
        data={"user_id": "user-route-1"},
        files={"files": ("guide.txt", b"hello world!", "text/plain")},
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["items"][0]["attachment"]["attachment_id"] == "att-1"
    assert payload["items"][0]["attachment"]["file_name"] == "guide.txt"
    assert fake_attachment_service.calls == [("user-route-1", ["guide.txt"])]


def test_upload_chat_attachments_route_returns_400_for_invalid_pdf(
    tmp_path,
) -> None:
    """Map malformed PDF uploads to a recoverable 400 response."""

    config = Settings(
        _env_file=None,
        app_sqlite_path=tmp_path / "state" / "knowcarp.sqlite3",
        attachments_dir=tmp_path / "attachments",
    )
    attachment_service = AttachmentService(
        config=config,
        attachment_store_=AttachmentStore(config),
    )
    app = create_app()
    app.dependency_overrides[get_campus_agent] = lambda: _FakeCampusAgent()
    app.dependency_overrides[get_attachment_service] = lambda: attachment_service
    client = TestClient(app)

    response = client.post(
        "/chat/attachments",
        files={"files": ("broken.pdf", b"not-a-real-pdf", "application/pdf")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "PDF 文件《broken.pdf》解析失败，请确认文件未损坏。"
    )


def test_get_chat_attachment_content_route(tmp_path) -> None:
    """Serve one stored image attachment for frontend preview rendering."""

    stored_path = tmp_path / "photo.png"
    stored_path.write_bytes(b"fake-image-bytes")

    class _FakeAttachmentService:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str | None]] = []

        def get_attachment_file(
            self,
            attachment_id: str,
            *,
            user_id: str | None,
        ) -> StoredAttachmentFile:
            self.calls.append((attachment_id, user_id))
            return StoredAttachmentFile(
                attachment=ChatAttachment(
                    attachment_id=attachment_id,
                    kind="image",
                    mime_type="image/png",
                    file_name="photo.png",
                    file_size=16,
                    summary="用户上传图片《photo.png》。",
                    extracted_text="",
                    created_at="2026-05-20T00:00:00Z",
                ),
                stored_path=stored_path,
            )

    app = create_app()
    fake_attachment_service = _FakeAttachmentService()
    app.dependency_overrides[get_campus_agent] = lambda: _FakeCampusAgent()
    app.dependency_overrides[get_attachment_service] = lambda: fake_attachment_service
    client = TestClient(app)

    response = client.get(
        "/chat/attachments/att-image-1/content",
        params={"user_id": "user-route-1"},
    )

    assert response.status_code == 200
    assert response.content == b"fake-image-bytes"
    assert response.headers["content-type"].startswith("image/png")
    assert "inline" in response.headers["content-disposition"]
    assert fake_attachment_service.calls == [("att-image-1", "user-route-1")]


def test_list_chat_conversations_route() -> None:
    """Return persisted conversation summaries for the frontend."""

    client, fake_agent = _build_client()

    response = client.get(
        "/chat/conversations",
        params={"user_id": "user-route-1", "limit": 5},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][0]["conversation_id"] == "conv-route-1"
    assert payload["items"][0]["message_count"] == 2
    assert fake_agent.list_calls == [("user-route-1", 5, None)]


def test_list_chat_conversations_route_supports_query_filter() -> None:
    """Forward the optional q parameter to the conversation list use case."""

    client, fake_agent = _build_client()

    response = client.get(
        "/chat/conversations",
        params={"user_id": "user-route-1", "limit": 5, "q": "图书馆"},
    )

    assert response.status_code == 200
    assert response.json()["items"][0]["conversation_id"] == "conv-route-1"
    assert fake_agent.list_calls == [("user-route-1", 5, "图书馆")]


def test_get_chat_conversation_messages_route() -> None:
    """Return persisted message history for one conversation."""

    client, fake_agent = _build_client()

    response = client.get(
        "/chat/conversations/conv-route-1/messages",
        params={"user_id": "user-route-1"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["conversation_id"] == "conv-route-1"
    assert payload["messages"][0]["role"] == "user"
    assert payload["messages"][1]["role"] == "assistant"
    assert fake_agent.message_calls == [("conv-route-1", "user-route-1")]


def test_get_chat_conversation_messages_route_returns_404_for_other_user() -> None:
    """Hide conversation existence when the user_id does not own it."""

    client, _ = _build_client()

    response = client.get(
        "/chat/conversations/conv-route-1/messages",
        params={"user_id": "other-user"},
    )

    assert response.status_code == 404


def test_delete_chat_conversation_route() -> None:
    """Delete persisted conversations for the current frontend user."""

    client, fake_agent = _build_client()

    response = client.delete(
        "/chat/conversations/conv-route-1",
        params={"user_id": "user-route-1"},
    )

    assert response.status_code == 204
    assert fake_agent.delete_calls == [("conv-route-1", "user-route-1")]


def test_delete_chat_conversation_route_returns_404_for_other_user() -> None:
    """Return not found when deleting a conversation not owned by the user."""

    client, _ = _build_client()

    response = client.delete(
        "/chat/conversations/conv-route-1",
        params={"user_id": "other-user"},
    )

    assert response.status_code == 404


def test_cors_preflight_allows_configured_frontend_origin() -> None:
    """Answer CORS preflight requests for the configured frontend origin."""

    client, _ = _build_client()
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

    client, _ = _build_client()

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
