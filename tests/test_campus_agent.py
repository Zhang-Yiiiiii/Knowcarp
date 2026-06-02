"""Tests for CampusAgent chat behavior."""

from datetime import datetime, timezone
from pathlib import Path
import sys

from langchain_core.documents import Document
from langchain_core.messages import AIMessageChunk
import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.agent.conversation_title import ConversationTitleResult
from app.agent.campus_agent import CampusAgent
from app.attachments.base import PreparedAttachment
from app.config import Settings
from app.llm.llm_client import FakeLLMClient
from app.models.schemas import (
    ChatAttachment,
    ChatAttachmentRef,
    ChatRequest,
    ChatRequestMessage,
    ConversationListResponse,
    ConversationMessage,
    ConversationMessagesResponse,
    ConversationSummary,
    RetrievedAnswer,
)
from app.persistence.attachment_store import AttachmentStore
from app.persistence.conversation_store import ConversationStore
from app.services.attachment_service import (
    AttachmentService,
    StoredAttachmentFile,
    UploadAttachmentInput,
)


class _FakeMessage:
    """Minimal fake message object for agent-state tests."""

    def __init__(
        self,
        message_type: str,
        content: str = "",
        artifact=None,
        name: str | None = None,
    ) -> None:
        self.type = message_type
        self.content = content
        self.artifact = artifact
        self.name = name


class _FakeRuntime:
    """Minimal fake runtime that records invocations."""

    def __init__(self, state: dict, stream_states: list[object] | None = None) -> None:
        self._state = state
        self._stream_states = stream_states or [state]
        self.invocations: list[tuple[dict, dict | None]] = []
        self.stream_invocations: list[tuple[dict, dict | None, str]] = []

    def invoke(self, state: dict, config: dict | None = None) -> dict:
        self.invocations.append((state, config))
        return self._state

    def stream(
        self,
        state: dict,
        config: dict | None = None,
        stream_mode: str = "values",
    ):
        self.stream_invocations.append((state, config, stream_mode))
        for stream_state in self._stream_states:
            yield stream_state


class _FakeQueryLogService:
    """Minimal fake query-log service used by tests."""

    def __init__(self) -> None:
        self.records: list[tuple[str, str | None, str]] = []

    def record_question(self, question: str, user_id: str | None, mode: str) -> None:
        self.records.append((question, user_id, mode))

    def top_questions(self, limit: int = 10) -> list:
        del limit
        return []


class _FakeRetrievalTool:
    """Minimal fake retrieval tool used by chat tests."""

    def __init__(self, documents: list[Document]) -> None:
        self._documents = documents
        self.questions: list[str] = []

    def retrieve(self, question: str):
        self.questions.append(question)
        return "<retrieved_context>stub</retrieved_context>", self._documents


class _FakeConversationStore:
    """Minimal fake conversation store used by chat tests."""

    def __init__(self) -> None:
        self.saved_turns: list[dict] = []
        self.list_calls: list[tuple[str | None, int, str | None]] = []
        self.message_calls: list[tuple[str, str | None]] = []
        self.delete_calls: list[tuple[str, str | None]] = []
        self.list_result = ConversationListResponse(items=[])
        self.messages: dict[str, ConversationMessagesResponse] = {}

    def save_turn(self, **kwargs) -> None:
        self.saved_turns.append(kwargs)

    def list_conversations(
        self,
        *,
        user_id: str | None = None,
        limit: int = 20,
        query: str | None = None,
    ) -> ConversationListResponse:
        self.list_calls.append((user_id, limit, query))
        return self.list_result

    def get_conversation_messages(
        self,
        conversation_id: str,
        *,
        user_id: str | None = None,
    ) -> ConversationMessagesResponse | None:
        self.message_calls.append((conversation_id, user_id))
        return self.messages.get(conversation_id)

    def delete_conversation(
        self,
        conversation_id: str,
        *,
        user_id: str | None = None,
    ) -> bool:
        self.delete_calls.append((conversation_id, user_id))
        return self.messages.pop(conversation_id, None) is not None


class _FakeConversationSearchService:
    """Minimal fake conversation search service used by tests."""

    def __init__(self, result: ConversationListResponse) -> None:
        self._result = result
        self.calls: list[tuple[str | None, int, str | None]] = []

    def list_conversations(
        self,
        *,
        user_id: str | None = None,
        limit: int = 20,
        query: str | None = None,
    ) -> ConversationListResponse:
        self.calls.append((user_id, limit, query))
        return self._result


class _FakeAttachmentService:
    """Minimal fake attachment service used by chat tests."""

    def __init__(
        self,
        prepared: list[PreparedAttachment] | None = None,
        message_attachments: dict[str, list[ChatAttachment]] | None = None,
        conversation_attachment_files: (
            dict[str, list[StoredAttachmentFile]] | None
        ) = None,
    ) -> None:
        self._prepared = prepared or []
        self._message_attachments = message_attachments or {}
        self._conversation_attachment_files = conversation_attachment_files or {}
        self.resolve_calls: list[tuple[str | None, list[str]]] = []
        self.link_calls: list[tuple[str, str, str | None, list[str]]] = []
        self.conversation_file_calls: list[tuple[str, str | None]] = []
        self.deleted_attachment_file_calls: list[list[str]] = []
        self.released_attachment_calls: list[tuple[str | None, list[str]]] = []
        self.attachment_store = object()

    def resolve_attachments(self, attachment_refs, *, user_id: str | None):
        attachment_ids = [ref.attachment_id for ref in attachment_refs]
        self.resolve_calls.append((user_id, attachment_ids))
        return list(self._prepared)

    def link_attachments(
        self,
        attachment_refs,
        *,
        conversation_id: str,
        message_id: str,
        user_id: str | None,
    ):
        attachment_ids = [ref.attachment_id for ref in attachment_refs]
        self.link_calls.append((conversation_id, message_id, user_id, attachment_ids))
        return []

    def list_message_attachments(self, message_id: str):
        return list(self._message_attachments.get(message_id, []))

    def list_conversation_attachment_files(
        self,
        conversation_id: str,
        *,
        user_id: str | None,
    ):
        self.conversation_file_calls.append((conversation_id, user_id))
        return list(self._conversation_attachment_files.get(conversation_id, []))

    def delete_attachment_files(self, attachment_files):
        self.deleted_attachment_file_calls.append(
            [item.attachment.attachment_id for item in attachment_files]
        )

    def release_unlinked_attachments(self, attachment_refs, *, user_id: str | None):
        attachment_ids = [ref.attachment_id for ref in attachment_refs]
        self.released_attachment_calls.append((user_id, attachment_ids))


class _ExplodingLLMClient:
    """Title client double that always fails."""

    def invoke_json(self, *, prompt: str, schema):
        del prompt, schema
        raise RuntimeError("llm unavailable")


class _ExplodingQueryLogService(_FakeQueryLogService):
    """Query-log double that simulates disk or filesystem failures."""

    def record_question(self, question: str, user_id: str | None, mode: str) -> None:
        del question, user_id, mode
        raise OSError("disk full")


class _FailingLinkAttachmentStore(AttachmentStore):
    """Attachment store double that fails during the transactional link step."""

    def link_attachments_in_connection(
        self,
        connection,
        attachment_ids: list[str],
        *,
        conversation_id: str,
        message_id: str,
        user_id: str | None,
        linked_at: datetime,
    ) -> list[ChatAttachment]:
        del connection, attachment_ids, conversation_id, message_id, user_id, linked_at
        raise RuntimeError("附件绑定失败")


def test_campus_agent_uses_agent_runtime_when_llm_is_configured(
    monkeypatch,
) -> None:
    """Use the LangChain runtime and extracted tool artifacts when available."""

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    config = Settings(_env_file=None)
    query_log = _FakeQueryLogService()
    conversation_store = _FakeConversationStore()
    retrieved_documents = [
        Document(
            page_content="图书馆借阅区工作日开放到 22:00。",
            metadata={
                "source_path": "data/raw/campus_guide.md",
                "file_name": "campus_guide.md",
                "score": 0.92,
            },
        )
    ]
    retrieval_tool = _FakeRetrievalTool(retrieved_documents)
    runtime = _FakeRuntime(
        {
            "messages": [
                _FakeMessage(
                    message_type="tool",
                    artifact=retrieved_documents,
                ),
                _FakeMessage(
                    message_type="ai",
                    content="图书馆借阅区工作日开放到 22:00。",
                ),
            ]
        }
    )

    def _legacy_answerer(_: str) -> RetrievedAnswer:
        raise AssertionError("Legacy answerer should not run when LLM is configured.")

    agent = CampusAgent(
        config=config,
        query_log_service_=query_log,
        legacy_answerer=_legacy_answerer,
        agent_runtime=runtime,
        retrieval_tool=retrieval_tool,
        conversation_store_=conversation_store,
    )
    request = ChatRequest(message=ChatRequestMessage(content="图书馆几点关门？"))

    response = agent.chat(request)

    assert response.message.content == "图书馆借阅区工作日开放到 22:00。"
    assert response.message.role == "assistant"
    assert response.mode == "rag+llm"
    assert response.knowledge_base_id == config.collection_name
    assert len(response.sources) == 1
    assert response.sources[0].file_name == "campus_guide.md"
    assert response.sources[0].score == 0.92
    assert retrieval_tool.questions == ["图书馆几点关门？"]
    assert runtime.invocations[0][0]["messages"][0]["role"] == "user"
    assert (
        "用户问题：图书馆几点关门？"
        in runtime.invocations[0][0]["messages"][0]["content"]
    )
    assert "<retrieved_context>" in runtime.invocations[0][0]["messages"][0]["content"]
    assert runtime.invocations[0][1] is not None
    assert (
        runtime.invocations[0][1]["configurable"]["thread_id"]
        == response.conversation_id
    )
    assert (
        conversation_store.saved_turns[0]["conversation_id"] == response.conversation_id
    )
    assert conversation_store.saved_turns[0]["mode"] == "rag+llm"
    assert query_log.records == [("图书馆几点关门？", None, "rag+llm")]


def test_campus_agent_falls_back_to_legacy_answer_without_llm(
    monkeypatch,
) -> None:
    """Keep the retrieval-only path when no LLM key is configured."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    config = Settings(_env_file=None)
    query_log = _FakeQueryLogService()
    conversation_store = _FakeConversationStore()
    asked_questions: list[str] = []

    def _legacy_answerer(question: str) -> RetrievedAnswer:
        asked_questions.append(question)
        return RetrievedAnswer(
            answer="当前未配置在线大模型。",
            mode="retrieval-only",
            sources=[],
        )

    runtime = _FakeRuntime({"messages": []})
    agent = CampusAgent(
        config=config,
        query_log_service_=query_log,
        legacy_answerer=_legacy_answerer,
        agent_runtime=runtime,
        conversation_store_=conversation_store,
    )
    request = ChatRequest(
        conversation_id="conv-1",
        user_id="user-1",
        message=ChatRequestMessage(
            message_id="msg-user-1",
            content="宿舍门禁时间是什么时候？",
        ),
    )

    response = agent.chat(request)

    assert asked_questions == ["宿舍门禁时间是什么时候？"]
    assert response.conversation_id == "conv-1"
    assert response.message.parent_message_id == "msg-user-1"
    assert response.mode == "retrieval-only"
    assert runtime.invocations == []
    assert conversation_store.saved_turns[0]["conversation_id"] == "conv-1"
    assert conversation_store.saved_turns[0]["mode"] == "retrieval-only"
    assert query_log.records == [
        ("宿舍门禁时间是什么时候？", "user-1", "retrieval-only")
    ]


def test_campus_agent_releases_unlinked_attachments_when_chat_fails(
    monkeypatch,
) -> None:
    """Best-effort cleanup should run when one send fails before linking."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    config = Settings(_env_file=None)
    attachment_service = _FakeAttachmentService(
        prepared=[
            PreparedAttachment(
                attachment_id="att-1",
                kind="text",
                mime_type="text/plain",
                file_name="guide.txt",
                file_size=12,
                created_at=datetime(2026, 5, 30, tzinfo=timezone.utc),
                summary="附件摘要",
                extracted_text="附件正文",
            )
        ]
    )

    def _legacy_answerer(_: str) -> RetrievedAnswer:
        raise RuntimeError("回答失败")

    agent = CampusAgent(
        config=config,
        legacy_answerer=_legacy_answerer,
        attachment_service_=attachment_service,
    )

    with pytest.raises(RuntimeError, match="回答失败"):
        agent.chat(
            ChatRequest(
                user_id="user-1",
                message=ChatRequestMessage(
                    attachments=[ChatAttachmentRef(attachment_id="att-1")]
                ),
            )
        )

    assert attachment_service.released_attachment_calls == [("user-1", ["att-1"])]


def test_campus_agent_does_not_leave_history_when_attachment_link_fails(
    tmp_path,
    monkeypatch,
) -> None:
    """A failed attachment bind must not leave a persisted conversation turn."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    config = Settings(
        _env_file=None,
        APP_SQLITE_PATH=tmp_path / "state" / "knowcarp.sqlite3",
        ATTACHMENTS_DIR=tmp_path / "attachments",
    )
    conversation_store = ConversationStore(config)
    attachment_store = _FailingLinkAttachmentStore(config)
    attachment_service = AttachmentService(
        config=config,
        attachment_store_=attachment_store,
    )
    uploaded = attachment_service.upload_files(
        [
            UploadAttachmentInput(
                file_name="guide.txt",
                mime_type="text/plain",
                content=b"hello world",
            )
        ],
        user_id="user-1",
    )
    attachment_id = uploaded[0].attachment_id
    agent = CampusAgent(
        config=config,
        conversation_store_=conversation_store,
        attachment_service_=attachment_service,
        legacy_answerer=lambda _: RetrievedAnswer(
            answer="我已阅读附件。",
            mode="retrieval-only",
            sources=[],
        ),
    )

    with pytest.raises(RuntimeError, match="附件绑定失败"):
        agent.chat(
            ChatRequest(
                conversation_id="conv-rollback-1",
                user_id="user-1",
                message=ChatRequestMessage(
                    message_id="msg-user-1",
                    content="请阅读附件",
                    attachments=[ChatAttachmentRef(attachment_id=attachment_id)],
                ),
            )
        )

    assert (
        conversation_store.get_conversation_messages(
            "conv-rollback-1",
            user_id="user-1",
        )
        is None
    )
    assert (
        attachment_store.get_attachment_records([attachment_id], user_id="user-1") == []
    )
    assert not any(path.is_file() for path in config.attachments_dir.rglob("*"))


def test_campus_agent_records_distinct_turn_timestamps(monkeypatch) -> None:
    """Persist separate user and assistant timestamps for one chat turn."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    config = Settings(_env_file=None)
    query_log = _FakeQueryLogService()
    conversation_store = _FakeConversationStore()
    timestamps = iter(
        [
            datetime(2026, 5, 20, 10, 0, 0, tzinfo=timezone.utc),
            datetime(2026, 5, 20, 10, 0, 3, tzinfo=timezone.utc),
        ]
    )

    def _legacy_answerer(_: str) -> RetrievedAnswer:
        return RetrievedAnswer(
            answer="图书馆借阅区工作日开放到 22:00。",
            mode="retrieval-only",
            sources=[],
        )

    agent = CampusAgent(
        config=config,
        query_log_service_=query_log,
        legacy_answerer=_legacy_answerer,
        conversation_store_=conversation_store,
        clock=lambda: next(timestamps),
    )

    response = agent.chat(
        ChatRequest(message=ChatRequestMessage(content="图书馆几点关门？"))
    )

    saved_turn = conversation_store.saved_turns[0]
    assert saved_turn["user_created_at"] == datetime(
        2026,
        5,
        20,
        10,
        0,
        0,
        tzinfo=timezone.utc,
    )
    assert saved_turn["assistant_created_at"] == datetime(
        2026,
        5,
        20,
        10,
        0,
        3,
        tzinfo=timezone.utc,
    )
    assert response.message.created_at == saved_turn["assistant_created_at"]


def test_campus_agent_ignores_query_log_failures_after_turn_is_saved(
    monkeypatch,
) -> None:
    """Analytics failures should not turn one successful chat into an error."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    config = Settings(_env_file=None)
    conversation_store = _FakeConversationStore()
    agent = CampusAgent(
        config=config,
        query_log_service_=_ExplodingQueryLogService(),
        legacy_answerer=lambda _: RetrievedAnswer(
            answer="当前未配置在线大模型。",
            mode="retrieval-only",
            sources=[],
        ),
        conversation_store_=conversation_store,
    )

    response = agent.chat(
        ChatRequest(message=ChatRequestMessage(content="宿舍门禁时间是什么时候？"))
    )

    assert response.mode == "retrieval-only"
    assert (
        conversation_store.saved_turns[0]["conversation_id"] == response.conversation_id
    )


def test_campus_agent_includes_uploaded_attachments_in_agent_input(monkeypatch) -> None:
    """Uploaded attachments should be converted into multimodal agent input."""

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    config = Settings(_env_file=None)
    runtime = _FakeRuntime(
        {
            "messages": [
                _FakeMessage(message_type="ai", content="我已经阅读了附件内容。")
            ]
        }
    )
    prepared_attachment = PreparedAttachment(
        attachment_id="att-1",
        kind="text",
        mime_type="text/plain",
        file_name="guide.txt",
        file_size=12,
        created_at=datetime(2026, 5, 20, tzinfo=timezone.utc),
        summary="测试附件内容",
        extracted_text="测试附件内容",
        content_block={
            "type": "text",
            "text": "用户上传的文本文件《guide.txt》内容如下：\n测试附件内容",
        },
    )
    attachment_service = _FakeAttachmentService(prepared=[prepared_attachment])
    conversation_store = _FakeConversationStore()
    agent = CampusAgent(
        config=config,
        agent_runtime=runtime,
        retrieval_tool=_FakeRetrievalTool([]),
        conversation_store_=conversation_store,
        attachment_service_=attachment_service,
        legacy_answerer=lambda _: (_ for _ in ()).throw(AssertionError("no legacy")),
    )

    response = agent.chat(
        ChatRequest(
            user_id="user-1",
            message=ChatRequestMessage(
                content="请总结附件内容",
                attachments=[ChatAttachmentRef(attachment_id="att-1")],
            ),
        )
    )

    request_content = runtime.invocations[0][0]["messages"][0]["content"]
    assert isinstance(request_content, list)
    assert request_content[0]["type"] == "text"
    assert request_content[1]["type"] == "text"
    assert "guide.txt" in request_content[1]["text"]
    assert attachment_service.resolve_calls == [("user-1", ["att-1"])]
    assert conversation_store.saved_turns[0]["attachment_ids"] == ["att-1"]
    assert (
        conversation_store.saved_turns[0]["attachment_store_"]
        is attachment_service.attachment_store
    )
    assert "guide.txt" in conversation_store.saved_turns[0]["user_content"]


def test_campus_agent_generates_llm_title_for_new_conversation(monkeypatch) -> None:
    """New conversations should persist an LLM-generated title when available."""

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    config = Settings(_env_file=None)
    query_log = _FakeQueryLogService()
    conversation_store = _FakeConversationStore()
    retrieved_documents = [
        Document(
            page_content="图书馆借阅区工作日开放到 22:00。",
            metadata={"file_name": "campus_guide.md", "score": 0.92},
        )
    ]
    runtime = _FakeRuntime(
        {
            "messages": [
                _FakeMessage(
                    message_type="ai", content="图书馆借阅区工作日开放到 22:00。"
                )
            ]
        }
    )
    title_client = FakeLLMClient(
        default=ConversationTitleResult(title="图书馆关门时间")
    )
    agent = CampusAgent(
        config=config,
        query_log_service_=query_log,
        legacy_answerer=lambda _: (_ for _ in ()).throw(AssertionError("no legacy")),
        agent_runtime=runtime,
        retrieval_tool=_FakeRetrievalTool(retrieved_documents),
        conversation_store_=conversation_store,
        title_llm_client=title_client,
    )

    response = agent.chat(
        ChatRequest(message=ChatRequestMessage(content="图书馆几点关门？"))
    )

    assert response.mode == "rag+llm"
    assert conversation_store.saved_turns[0]["title"] == "图书馆关门时间"
    assert len(title_client.calls) == 1


def test_campus_agent_skips_title_generation_for_existing_conversation(
    monkeypatch,
) -> None:
    """Follow-up turns should not call the title LLM again."""

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    config = Settings(_env_file=None)
    conversation_store = _FakeConversationStore()
    title_client = FakeLLMClient(default=ConversationTitleResult(title="不应该被调用"))
    runtime = _FakeRuntime(
        {
            "messages": [
                _FakeMessage(
                    message_type="ai", content="图书馆借阅区工作日开放到 22:00。"
                )
            ]
        }
    )
    agent = CampusAgent(
        config=config,
        agent_runtime=runtime,
        retrieval_tool=_FakeRetrievalTool([]),
        conversation_store_=conversation_store,
        title_llm_client=title_client,
        legacy_answerer=lambda _: (_ for _ in ()).throw(AssertionError("no legacy")),
    )

    agent.chat(
        ChatRequest(
            conversation_id="conv-1",
            message=ChatRequestMessage(content="继续追问图书馆几点关门？"),
        )
    )

    assert title_client.calls == []
    assert conversation_store.saved_turns[0]["title"] is None


def test_campus_agent_falls_back_to_legacy_title_when_title_llm_fails(
    monkeypatch,
) -> None:
    """Title generation failures must not affect the main chat flow."""

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    config = Settings(_env_file=None)
    conversation_store = _FakeConversationStore()
    runtime = _FakeRuntime(
        {
            "messages": [
                _FakeMessage(
                    message_type="ai", content="图书馆借阅区工作日开放到 22:00。"
                )
            ]
        }
    )
    agent = CampusAgent(
        config=config,
        agent_runtime=runtime,
        retrieval_tool=_FakeRetrievalTool([]),
        conversation_store_=conversation_store,
        title_llm_client=_ExplodingLLMClient(),
        legacy_answerer=lambda _: (_ for _ in ()).throw(AssertionError("no legacy")),
    )

    agent.chat(ChatRequest(message=ChatRequestMessage(content="图书馆几点关门？")))

    assert conversation_store.saved_turns[0]["title"] == "图书馆几点关门？"


def test_campus_agent_does_not_call_title_llm_in_retrieval_only_mode(
    monkeypatch,
) -> None:
    """Retrieval-only mode keeps the old title rule and skips title LLM calls."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    config = Settings(_env_file=None)
    conversation_store = _FakeConversationStore()
    title_client = FakeLLMClient(default=ConversationTitleResult(title="不应该被调用"))
    agent = CampusAgent(
        config=config,
        conversation_store_=conversation_store,
        title_llm_client=title_client,
        legacy_answerer=lambda _: RetrievedAnswer(
            answer="当前未配置在线大模型。",
            mode="retrieval-only",
            sources=[],
        ),
    )

    agent.chat(
        ChatRequest(message=ChatRequestMessage(content="宿舍门禁时间是什么时候？"))
    )

    assert title_client.calls == []
    assert conversation_store.saved_turns[0]["title"] == "宿舍门禁时间是什么时候？"


def test_campus_agent_streams_chat_events_when_llm_is_configured(
    monkeypatch,
) -> None:
    """Emit started, delta, and completed events for one streamed turn."""

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    config = Settings(_env_file=None)
    query_log = _FakeQueryLogService()
    conversation_store = _FakeConversationStore()
    retrieved_documents = [
        Document(
            page_content="图书馆借阅区工作日开放到 22:00。",
            metadata={
                "source_path": "data/raw/campus_guide.md",
                "file_name": "campus_guide.md",
                "score": 0.92,
            },
        )
    ]
    retrieval_tool = _FakeRetrievalTool(retrieved_documents)
    final_state = {
        "messages": [
            _FakeMessage(
                message_type="tool",
                artifact=retrieved_documents,
            ),
            _FakeMessage(
                message_type="ai",
                content="图书馆借阅区工作日开放到 22:00。",
            ),
        ]
    }
    stream_states = [
        (
            _FakeMessage(
                message_type="tool",
                name="retrieve_campus_knowledge",
                artifact=retrieved_documents,
            ),
            {"langgraph_node": "tools"},
        ),
        (AIMessageChunk(content="图书馆"), {"langgraph_node": "model"}),
        (
            AIMessageChunk(content="借阅区工作日开放到 22:00。"),
            {"langgraph_node": "model"},
        ),
    ]
    runtime = _FakeRuntime(final_state, stream_states=stream_states)

    def _legacy_answerer(_: str) -> RetrievedAnswer:
        raise AssertionError("Legacy answerer should not run when LLM is configured.")

    agent = CampusAgent(
        config=config,
        query_log_service_=query_log,
        legacy_answerer=_legacy_answerer,
        agent_runtime=runtime,
        retrieval_tool=retrieval_tool,
        conversation_store_=conversation_store,
    )
    request = ChatRequest(
        conversation_id="conv-42",
        user_id="user-42",
        message=ChatRequestMessage(
            message_id="msg-user-42",
            content="图书馆几点关门？",
        ),
        stream=True,
    )

    events = list(agent.stream_chat(request))

    assert events[0].event == "conversation.started"
    assert events[0].data["conversation_id"] == "conv-42"
    assert events[0].data["user_message_id"] == "msg-user-42"
    assert events[1].event == "message.status"
    assert events[1].data["phase"] == "thinking"
    assert events[2].event == "message.status"
    assert events[2].data["phase"] == "retrieving"
    assert events[3].event == "message.status"
    assert events[3].data["phase"] == "responding"
    assert events[4].event == "message.status"
    assert events[4].data["phase"] == "tool_calling"
    assert events[4].data["tool_name"] == "retrieve_campus_knowledge"
    assert events[5].event == "message.status"
    assert events[5].data["phase"] == "responding"
    assert events[6].event == "message.delta"
    assert events[6].data["delta"] == "图书馆"
    assert events[7].event == "message.delta"
    assert events[7].data["delta"] == "借阅区工作日开放到 22:00。"
    assert events[8].event == "message.completed"
    assert events[8].data["conversation_id"] == "conv-42"
    assert events[8].data["message"]["content"] == "图书馆借阅区工作日开放到 22:00。"
    assert events[8].data["sources"][0]["file_name"] == "campus_guide.md"
    assert runtime.stream_invocations[0][2] == "messages"
    assert retrieval_tool.questions == ["图书馆几点关门？"]
    assert (
        "用户问题：图书馆几点关门？"
        in runtime.stream_invocations[0][0]["messages"][0]["content"]
    )
    assert conversation_store.saved_turns[0]["conversation_id"] == "conv-42"
    assert query_log.records == [("图书馆几点关门？", "user-42", "rag+llm")]


def test_campus_agent_streams_status_events_for_legacy_path(monkeypatch) -> None:
    """Keep status phases available even without an online LLM."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    config = Settings(_env_file=None)

    def _legacy_answerer(_: str) -> RetrievedAnswer:
        return RetrievedAnswer(
            answer="当前未配置在线大模型。",
            mode="retrieval-only",
            sources=[],
        )

    agent = CampusAgent(
        config=config,
        legacy_answerer=_legacy_answerer,
    )

    events = list(
        agent.stream_chat(
            ChatRequest(
                message=ChatRequestMessage(content="宿舍门禁时间是什么时候？"),
                stream=True,
            )
        )
    )

    assert [event.event for event in events[:4]] == [
        "conversation.started",
        "message.status",
        "message.status",
        "message.status",
    ]
    assert [event.data["phase"] for event in events[1:4]] == [
        "thinking",
        "retrieving",
        "responding",
    ]
    assert events[4].event == "message.delta"
    assert events[5].event == "message.completed"


def test_campus_agent_stream_emits_error_event_on_non_runtime_error(
    monkeypatch,
) -> None:
    """Any failure during streaming must surface as an error event, not propagate."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    config = Settings(_env_file=None)

    def _legacy_answerer(_: str) -> RetrievedAnswer:
        raise ValueError("检索服务不可用")

    agent = CampusAgent(
        config=config,
        legacy_answerer=_legacy_answerer,
    )

    events = list(
        agent.stream_chat(
            ChatRequest(
                message=ChatRequestMessage(content="图书馆几点关门？"),
                stream=True,
            )
        )
    )

    # 不应抛出，最后一个事件必须是 error，且带可读 detail。
    assert events[-1].event == "error"
    assert events[-1].data["detail"] == "检索服务不可用"


def test_campus_agent_stream_releases_unlinked_attachments_on_error(
    monkeypatch,
) -> None:
    """Streaming failures should also release still-unlinked attachments."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    config = Settings(_env_file=None)
    attachment_service = _FakeAttachmentService(
        prepared=[
            PreparedAttachment(
                attachment_id="att-1",
                kind="text",
                mime_type="text/plain",
                file_name="guide.txt",
                file_size=12,
                created_at=datetime(2026, 5, 30, tzinfo=timezone.utc),
                summary="附件摘要",
                extracted_text="附件正文",
            )
        ]
    )

    def _legacy_answerer(_: str) -> RetrievedAnswer:
        raise ValueError("检索服务不可用")

    agent = CampusAgent(
        config=config,
        legacy_answerer=_legacy_answerer,
        attachment_service_=attachment_service,
    )

    events = list(
        agent.stream_chat(
            ChatRequest(
                user_id="user-1",
                message=ChatRequestMessage(
                    attachments=[ChatAttachmentRef(attachment_id="att-1")]
                ),
                stream=True,
            )
        )
    )

    assert events[-1].event == "error"
    assert attachment_service.released_attachment_calls == [("user-1", ["att-1"])]


def test_campus_agent_stream_does_not_emit_completed_when_persist_fails(
    tmp_path,
    monkeypatch,
) -> None:
    """Streaming should end with error only when transactional persistence fails."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    config = Settings(
        _env_file=None,
        APP_SQLITE_PATH=tmp_path / "state" / "knowcarp.sqlite3",
        ATTACHMENTS_DIR=tmp_path / "attachments",
    )
    conversation_store = ConversationStore(config)
    attachment_store = _FailingLinkAttachmentStore(config)
    attachment_service = AttachmentService(
        config=config,
        attachment_store_=attachment_store,
    )
    uploaded = attachment_service.upload_files(
        [
            UploadAttachmentInput(
                file_name="guide.txt",
                mime_type="text/plain",
                content=b"hello world",
            )
        ],
        user_id="user-1",
    )
    attachment_id = uploaded[0].attachment_id
    agent = CampusAgent(
        config=config,
        conversation_store_=conversation_store,
        attachment_service_=attachment_service,
        legacy_answerer=lambda _: RetrievedAnswer(
            answer="当前未配置在线大模型。",
            mode="retrieval-only",
            sources=[],
        ),
    )

    events = list(
        agent.stream_chat(
            ChatRequest(
                conversation_id="conv-stream-rollback",
                user_id="user-1",
                message=ChatRequestMessage(
                    message_id="msg-user-stream",
                    content="请阅读附件",
                    attachments=[ChatAttachmentRef(attachment_id=attachment_id)],
                ),
                stream=True,
            )
        )
    )

    assert all(event.event != "message.completed" for event in events)
    assert events[-1].event == "error"
    assert (
        conversation_store.get_conversation_messages(
            "conv-stream-rollback",
            user_id="user-1",
        )
        is None
    )


def test_campus_agent_lists_persisted_conversations() -> None:
    """Expose persisted conversations for frontend list views."""

    search_result = ConversationListResponse(
        items=[
            ConversationSummary(
                conversation_id="conv-1",
                user_id="user-1",
                knowledge_base_id="campus_knowledge",
                title="图书馆几点关门？",
                created_at="2026-05-20T00:00:00Z",
                updated_at="2026-05-20T00:01:00Z",
                last_message_at="2026-05-20T00:01:00Z",
                last_message_preview="图书馆借阅区工作日开放到 22:00。",
                message_count=2,
            )
        ]
    )
    conversation_search = _FakeConversationSearchService(search_result)
    agent = CampusAgent(conversation_search_service_=conversation_search)

    response = agent.list_conversations(limit=5, user_id="user-1", query="图书馆")

    assert response.items[0].conversation_id == "conv-1"
    assert conversation_search.calls == [("user-1", 5, "图书馆")]


def test_campus_agent_returns_persisted_conversation_messages() -> None:
    """Expose persisted conversation history for frontend detail views."""

    conversation_store = _FakeConversationStore()
    attachment = ChatAttachment(
        attachment_id="att-1",
        kind="text",
        mime_type="text/plain",
        file_name="guide.txt",
        file_size=12,
        summary="测试附件",
        extracted_text="测试附件正文",
        created_at="2026-05-20T00:00:00Z",
    )
    conversation_store.messages["conv-1"] = ConversationMessagesResponse(
        conversation_id="conv-1",
        user_id="user-1",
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
                content="图书馆借阅区工作日开放到 22:00。",
                created_at="2026-05-20T00:01:00Z",
                parent_message_id="msg-user-1",
                mode="rag+llm",
                sources=[],
            ),
        ],
    )
    agent = CampusAgent(
        conversation_store_=conversation_store,
        attachment_service_=_FakeAttachmentService(
            message_attachments={"msg-user-1": [attachment]}
        ),
    )

    response = agent.get_conversation_messages("conv-1", user_id="user-1")

    assert response.messages[0].role == "user"
    assert response.messages[0].attachments[0].attachment_id == "att-1"
    assert response.messages[1].role == "assistant"
    assert conversation_store.message_calls == [("conv-1", "user-1")]


def test_campus_agent_deletes_persisted_conversation() -> None:
    """Delete persisted conversations through the conversation store."""

    conversation_store = _FakeConversationStore()
    conversation_store.messages["conv-1"] = ConversationMessagesResponse(
        conversation_id="conv-1",
        user_id="user-1",
        knowledge_base_id="campus_knowledge",
        title="图书馆几点关门？",
        created_at="2026-05-20T00:00:00Z",
        updated_at="2026-05-20T00:01:00Z",
        messages=[],
    )
    attachment_service = _FakeAttachmentService(
        conversation_attachment_files={
            "conv-1": [
                StoredAttachmentFile(
                    attachment=ChatAttachment(
                        attachment_id="att-1",
                        kind="text",
                        mime_type="text/plain",
                        file_name="guide.txt",
                        file_size=12,
                        summary="测试附件",
                        extracted_text="测试附件正文",
                        created_at="2026-05-20T00:00:00Z",
                    ),
                    stored_path=Path("data/attachments/att-1/guide.txt"),
                )
            ]
        }
    )
    agent = CampusAgent(
        conversation_store_=conversation_store,
        attachment_service_=attachment_service,
    )

    agent.delete_conversation("conv-1", user_id="user-1")

    assert conversation_store.delete_calls == [("conv-1", "user-1")]
    assert attachment_service.conversation_file_calls == [("conv-1", "user-1")]
    assert attachment_service.deleted_attachment_file_calls == [["att-1"]]
