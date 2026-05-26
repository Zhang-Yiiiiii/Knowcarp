"""Application-level agent that orchestrates chat requests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Iterator
from uuid import uuid4

from langchain_core.documents import Document

from app.agent.runtime import AgentRuntimeFactory, CheckpointFactory
from app.agent.tools import KnowledgeRetrievalTool
from app.config import Settings, settings
from app.llm import ChatModelFactory
from app.models.schemas import (
    ChatRequest,
    ChatResponse,
    ChatResponseMessage,
    ChatStreamEvent,
    ConversationListResponse,
    ConversationMessagesResponse,
    GroundingInfo,
    HotQuestionResponse,
    RetrievedAnswer,
    SourceSnippet,
)
from app.persistence.conversation_store import ConversationStore, conversation_store
from app.rag.answering import answer_question
from app.rag.grounding import GroundingEvaluator
from app.services.query_log import QueryLogService, query_log_service
from app.utils.text_utils import format_retrieved_context, truncate_text
from app.utils.time_utils import utc_now


@dataclass(frozen=True)
class _ChatContext:
    """Identifiers and metadata shared across one assistant turn."""

    conversation_id: str
    user_message_id: str
    assistant_message_id: str
    knowledge_base_id: str
    user_created_at: datetime


class CampusAgent:
    """Coordinate chat requests and query log persistence."""

    def __init__(
        self,
        config: Settings = settings,
        query_log_service_: QueryLogService = query_log_service,
        legacy_answerer: Callable[[str], RetrievedAnswer] = answer_question,
        agent_runtime: Any | None = None,
        retrieval_tool: KnowledgeRetrievalTool | None = None,
        grounding_evaluator: GroundingEvaluator | None = None,
        conversation_store_: ConversationStore = conversation_store,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        """Store the dependencies used to answer campus questions.

        Args:
            config: Runtime settings loaded from environment variables.
            query_log_service_: Service that persists question metadata.
            legacy_answerer: Existing retrieval-only answer function.
            agent_runtime: Optional prebuilt runtime for tests or overrides.
            retrieval_tool: Optional retrieval adapter for tests or overrides.
            conversation_store_: Persistence adapter for chat history.
            clock: Time provider used for persisted timestamps.
        """

        self._config = config
        self._query_log_service = query_log_service_
        self._legacy_answerer = legacy_answerer
        self._agent_runtime = agent_runtime
        self._retrieval_tool = retrieval_tool
        self._grounding_evaluator = grounding_evaluator
        self._conversation_store = conversation_store_
        self._clock = clock

    def chat(self, request: ChatRequest) -> ChatResponse:
        """Create one assistant reply for the incoming chat message."""

        context = self._build_chat_context(request)
        if self._config.llm_api_key:
            response = self._chat_with_agent(request, context)
        else:
            response = self._chat_with_legacy(request, context)

        self._record_chat_turn(request, response, context)
        return response

    def stream_chat(self, request: ChatRequest) -> Iterator[ChatStreamEvent]:
        """Stream one assistant reply as structured chat events."""

        def _event_iterator() -> Iterator[ChatStreamEvent]:
            try:
                context = self._build_chat_context(request)
                yield ChatStreamEvent(
                    event="conversation.started",
                    data={
                        "conversation_id": context.conversation_id,
                        "user_message_id": context.user_message_id,
                        "assistant_message_id": context.assistant_message_id,
                        "knowledge_base_id": context.knowledge_base_id,
                        "mode": (
                            "rag+llm" if self._config.llm_api_key else "retrieval-only"
                        ),
                    },
                )
                if self._config.llm_api_key:
                    response = yield from self._stream_with_agent(request, context)
                else:
                    response = yield from self._stream_with_legacy(request, context)
                self._record_chat_turn(request, response, context)
            except RuntimeError as exc:
                yield ChatStreamEvent(event="error", data={"detail": str(exc)})

        return _event_iterator()

    def hot_questions(self, limit: int = 10) -> HotQuestionResponse:
        """Return the most frequently asked questions from the query log."""

        return HotQuestionResponse(
            items=self._query_log_service.top_questions(limit=limit)
        )

    def list_conversations(
        self,
        limit: int = 20,
        user_id: str | None = None,
    ) -> ConversationListResponse:
        """Return persisted conversations ordered by latest activity."""

        return self._conversation_store.list_conversations(
            user_id=user_id,
            limit=limit,
        )

    def get_conversation_messages(
        self,
        conversation_id: str,
    ) -> ConversationMessagesResponse:
        """Return one persisted conversation with its full message history."""

        result = self._conversation_store.get_conversation_messages(conversation_id)
        if result is None:
            raise RuntimeError(f"会话 {conversation_id} 不存在。")
        return result

    def _chat_with_agent(
        self,
        request: ChatRequest,
        context: _ChatContext,
    ) -> ChatResponse:
        """Answer a question through the LangChain agent runtime."""

        _, retrieved_documents = self._get_retrieval_tool().retrieve(
            request.message.content
        )
        state = self._get_agent_runtime().invoke(
            self._build_agent_input_state(request, retrieved_documents),
            config=self._build_agent_config(context),
        )
        sources = self._extract_sources(state) or self._documents_to_sources(
            retrieved_documents
        )
        answer = self._extract_answer_text(state)
        if not answer:
            answer = "未生成有效回答，请稍后重试。"
        grounding = self._get_grounding_evaluator().evaluate(
            request.message.content,
            retrieved_documents,
        )

        return self._build_chat_response(
            context=context,
            answer=answer,
            mode="rag+llm",
            sources=sources,
            grounding=grounding,
        )

    def _chat_with_legacy(
        self,
        request: ChatRequest,
        context: _ChatContext,
    ) -> ChatResponse:
        """Answer a question through the retrieval-only fallback path."""

        result = self._legacy_answerer(request.message.content)
        return self._build_chat_response(
            context=context,
            answer=result.answer,
            mode=result.mode,
            sources=result.sources,
        )

    def _stream_with_agent(
        self,
        request: ChatRequest,
        context: _ChatContext,
    ) -> Iterator[ChatStreamEvent]:
        """Stream one LLM-backed assistant turn as chat events."""

        _, retrieved_documents = self._get_retrieval_tool().retrieve(
            request.message.content
        )
        full_answer = ""
        latest_sources = self._documents_to_sources(retrieved_documents)

        for state in self._get_agent_runtime().stream(
            self._build_agent_input_state(request, retrieved_documents),
            config=self._build_agent_config(context),
            stream_mode="messages",
        ):
            latest_sources = self._extract_stream_sources(state) or latest_sources
            delta = self._extract_stream_delta(state, full_answer)
            if not delta:
                continue

            full_answer += delta
            yield ChatStreamEvent(
                event="message.delta",
                data={
                    "conversation_id": context.conversation_id,
                    "message_id": context.assistant_message_id,
                    "delta": delta,
                },
            )

        if not full_answer:
            full_answer = "未生成有效回答，请稍后重试。"
        grounding = self._get_grounding_evaluator().evaluate(
            request.message.content,
            retrieved_documents,
        )

        response = self._build_chat_response(
            context=context,
            answer=full_answer,
            mode="rag+llm",
            sources=latest_sources,
            grounding=grounding,
        )
        yield ChatStreamEvent(
            event="message.completed",
            data=response.model_dump(mode="json"),
        )
        return response

    def _stream_with_legacy(
        self,
        request: ChatRequest,
        context: _ChatContext,
    ) -> Iterator[ChatStreamEvent]:
        """Stream one retrieval-only assistant turn as chat events."""

        result = self._legacy_answerer(request.message.content)
        yield ChatStreamEvent(
            event="message.delta",
            data={
                "conversation_id": context.conversation_id,
                "message_id": context.assistant_message_id,
                "delta": result.answer,
            },
        )
        response = self._build_chat_response(
            context=context,
            answer=result.answer,
            mode=result.mode,
            sources=result.sources,
        )
        yield ChatStreamEvent(
            event="message.completed",
            data=response.model_dump(mode="json"),
        )
        return response

    def _get_agent_runtime(self) -> Any:
        """Build and cache the LangChain runtime used for LLM-backed answers."""

        if self._agent_runtime is None:
            runtime_factory = AgentRuntimeFactory(
                config=self._config,
                model_factory=ChatModelFactory(self._config),
                checkpoint_factory=CheckpointFactory(self._config),
            )
            self._agent_runtime = runtime_factory.build(
                tools=[KnowledgeRetrievalTool().as_tool()]
            )
        return self._agent_runtime

    def _get_retrieval_tool(self) -> KnowledgeRetrievalTool:
        """Build and cache the retrieval adapter used for grounding."""

        if self._retrieval_tool is None:
            self._retrieval_tool = KnowledgeRetrievalTool()
        return self._retrieval_tool

    def _get_grounding_evaluator(self) -> GroundingEvaluator:
        """Build and cache the evaluator that judges answer grounding."""

        if self._grounding_evaluator is None:
            self._grounding_evaluator = GroundingEvaluator(config=self._config)
        return self._grounding_evaluator

    def _build_chat_context(self, request: ChatRequest) -> _ChatContext:
        """Resolve identifiers and storage scope for one chat turn."""

        knowledge_base_id = self._resolve_knowledge_base_id(request)
        conversation_id = request.conversation_id or str(uuid4())
        user_message_id = request.message.message_id or str(uuid4())
        return _ChatContext(
            conversation_id=conversation_id,
            user_message_id=user_message_id,
            assistant_message_id=str(uuid4()),
            knowledge_base_id=knowledge_base_id,
            user_created_at=self._clock(),
        )

    def _resolve_knowledge_base_id(self, request: ChatRequest) -> str:
        """Validate and return the target knowledge base identifier."""

        knowledge_base_id = request.knowledge_base_id or self._config.collection_name
        if knowledge_base_id != self._config.collection_name:
            raise RuntimeError(f"当前仅支持默认知识库 {self._config.collection_name}。")
        return knowledge_base_id

    def _build_agent_input_state(
        self,
        request: ChatRequest,
        retrieved_documents: list[Document],
    ) -> dict[str, Any]:
        """Convert one chat request into a grounded agent input state."""

        return {
            "messages": [
                {
                    "role": request.message.role,
                    "content": self._build_grounded_user_content(
                        request.message.content,
                        retrieved_documents,
                    ),
                }
            ]
        }

    def _build_grounded_user_content(
        self,
        question: str,
        retrieved_documents: list[Document],
    ) -> str:
        """Compose one grounded user message with pre-retrieved context."""

        if not retrieved_documents:
            return question

        lines = [
            f"用户问题：{question}",
            "",
            "以下是系统预先从校园知识库中检索到的相关内容。",
            "请优先基于这些内容回答；如果仍不够，再继续调用检索工具。",
            "",
            format_retrieved_context(
                retrieved_documents,
                max_documents=self._config.similarity_top_k,
                per_document_limit=1200,
            ),
        ]
        return "\n".join(lines).strip()

    def _build_agent_config(self, context: _ChatContext) -> dict[str, Any]:
        """Build the LangGraph config used for one conversation turn."""

        return {"configurable": {"thread_id": context.conversation_id}}

    def _record_chat_turn(
        self,
        request: ChatRequest,
        response: ChatResponse,
        context: _ChatContext,
    ) -> None:
        """Persist the user message metadata for later analytics."""

        self._conversation_store.save_turn(
            conversation_id=response.conversation_id,
            user_id=request.user_id,
            knowledge_base_id=response.knowledge_base_id,
            user_message_id=response.message.parent_message_id,
            user_content=request.message.content,
            user_created_at=context.user_created_at,
            assistant_message_id=response.message.message_id,
            assistant_content=response.message.content,
            assistant_created_at=response.message.created_at,
            mode=response.mode,
            sources=response.sources,
        )
        self._query_log_service.record_question(
            question=request.message.content,
            user_id=request.user_id,
            mode=response.mode,
        )

    def _build_chat_response(
        self,
        context: _ChatContext,
        answer: str,
        mode: str,
        sources: list[SourceSnippet],
        finish_reason: str = "stop",
        grounding: GroundingInfo | None = None,
    ) -> ChatResponse:
        """Assemble one structured assistant message response."""

        return ChatResponse(
            conversation_id=context.conversation_id,
            message=ChatResponseMessage(
                message_id=context.assistant_message_id,
                role="assistant",
                content=answer,
                created_at=self._clock(),
                parent_message_id=context.user_message_id,
            ),
            mode=mode,
            knowledge_base_id=context.knowledge_base_id,
            sources=sources,
            finish_reason=finish_reason,
            grounding=grounding,
        )

    def _extract_answer_text(self, state: dict[str, Any]) -> str:
        """Extract the final AI answer text from the agent state."""

        for message in reversed(state.get("messages", [])):
            if self._get_message_value(message, "type") != "ai":
                continue

            content = self._get_message_value(message, "content")
            answer = self._flatten_message_content(content)
            if answer:
                return answer
        return ""

    def _extract_sources(self, state: dict[str, Any]) -> list[SourceSnippet]:
        """Collect source snippets from tool artifacts in the agent state."""

        snippets: list[SourceSnippet] = []
        seen_keys: set[tuple[str, str, str]] = set()

        for message in state.get("messages", []):
            artifact = self._get_message_value(message, "artifact")
            for document in self._iter_documents(artifact):
                snippet = self._to_source_snippet(document)
                dedupe_key = (
                    snippet.source_path,
                    snippet.file_name,
                    snippet.snippet,
                )
                if dedupe_key in seen_keys:
                    continue
                seen_keys.add(dedupe_key)
                snippets.append(snippet)

        return snippets

    def _iter_documents(self, artifact: Any) -> list[Document]:
        """Normalize a tool artifact into LangChain document objects."""

        if artifact is None:
            return []

        items = artifact if isinstance(artifact, list) else [artifact]
        documents: list[Document] = []
        for item in items:
            document = self._coerce_document(item)
            if document is not None:
                documents.append(document)
        return documents

    def _coerce_document(self, value: Any) -> Document | None:
        """Convert one artifact item into a document when possible."""

        if isinstance(value, Document):
            return value

        if isinstance(value, dict) and "page_content" in value:
            return Document(
                page_content=str(value.get("page_content", "")),
                metadata=dict(value.get("metadata", {}) or {}),
            )

        if hasattr(value, "page_content") and hasattr(value, "metadata"):
            return Document(
                page_content=str(getattr(value, "page_content", "")),
                metadata=dict(getattr(value, "metadata", {}) or {}),
            )

        return None

    def _to_source_snippet(self, document: Document) -> SourceSnippet:
        """Convert one retrieved document artifact into an API source snippet."""

        metadata = dict(document.metadata or {})
        score = metadata.get("score")
        try:
            score_value = float(score) if score is not None else None
        except (TypeError, ValueError):
            score_value = None

        return SourceSnippet(
            source_path=str(metadata.get("source_path", "")),
            file_name=str(metadata.get("file_name", "")),
            snippet=truncate_text(document.page_content),
            score=score_value,
        )

    def _documents_to_sources(
        self,
        documents: list[Document],
    ) -> list[SourceSnippet]:
        """Convert a list of retrieved documents into API source snippets."""

        return [self._to_source_snippet(document) for document in documents]

    def _extract_delta_text(self, previous: str, current: str) -> str:
        """Return the newly generated text between two streamed snapshots."""

        if not current or current == previous:
            return ""
        if current.startswith(previous):
            return current[len(previous) :]
        return current

    def _extract_stream_sources(self, stream_item: Any) -> list[SourceSnippet]:
        """Collect source snippets when one streamed item carries state data."""

        if isinstance(stream_item, dict):
            return self._extract_sources(stream_item)
        return []

    def _extract_stream_delta(self, stream_item: Any, previous: str) -> str:
        """Extract delta text from either message chunks or state snapshots."""

        if isinstance(stream_item, tuple) and stream_item:
            message = stream_item[0]
            message_type = str(self._get_message_value(message, "type") or "")
            if "ai" not in message_type.lower():
                return ""

            content = self._get_message_value(message, "content")
            return self._flatten_stream_chunk_content(content)

        if isinstance(stream_item, dict):
            current_answer = self._extract_answer_text(stream_item)
            return self._extract_delta_text(previous, current_answer)

        return ""

    def _get_message_value(self, message: Any, key: str) -> Any:
        """Read a field from either a LangChain message object or a dict."""

        if isinstance(message, dict):
            return message.get(key)
        return getattr(message, key, None)

    def _flatten_message_content(self, content: Any) -> str:
        """Flatten structured message content into plain response text."""

        if isinstance(content, str):
            return content.strip()

        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, str):
                    text = item
                elif isinstance(item, dict):
                    text = str(item.get("text", ""))
                else:
                    text = str(item)

                text = text.strip()
                if text:
                    parts.append(text)
            return "\n".join(parts)

        if content is None:
            return ""

        return str(content).strip()

    def _flatten_stream_chunk_content(self, content: Any) -> str:
        """Flatten one streamed message chunk while preserving whitespace."""

        if isinstance(content, str):
            return content

        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict):
                    text = item.get("text")
                    if text is not None:
                        parts.append(str(text))
                elif item is not None:
                    parts.append(str(item))
            return "".join(parts)

        if content is None:
            return ""

        return str(content)


campus_agent = CampusAgent()
