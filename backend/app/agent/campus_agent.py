"""Application-level agent that orchestrates chat requests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Iterator
from uuid import uuid4

from langchain_core.documents import Document

from app.agent.conversation_title import generate_conversation_title
from app.agent.runtime import AgentRuntimeFactory, CheckpointFactory
from app.agent.tools import KnowledgeRetrievalTool, WebSearchTool
from app.attachments.base import PreparedAttachment
from app.config import Settings, settings
from app.llm import ChatModelFactory
from app.llm.llm_client import LLMClient, OpenAILLMClient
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
from app.services.attachment_service import AttachmentService, attachment_service
from app.services.conversation_search import ConversationSearchService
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
    conversation_title: str | None = None


@dataclass(frozen=True)
class _ResolvedRequestInput:
    """Normalized text and attachments used throughout one user turn."""

    query_text: str
    persisted_content: str
    title_seed: str
    attachments: tuple[PreparedAttachment, ...] = ()


_STATUS_LABELS = {
    "thinking": "正在思考",
    "retrieving": "正在检索知识库",
    "responding": "正在组织回答",
}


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
        attachment_service_: AttachmentService = attachment_service,
        title_llm_client: LLMClient | None = None,
        conversation_search_service_: ConversationSearchService | None = None,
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
            title_llm_client: Optional structured-output LLM used for titles.
            conversation_search_service_: Optional conversation search service.
            clock: Time provider used for persisted timestamps.
        """

        self._config = config
        self._query_log_service = query_log_service_
        self._legacy_answerer = legacy_answerer
        self._agent_runtime = agent_runtime
        self._retrieval_tool = retrieval_tool
        self._grounding_evaluator = grounding_evaluator
        self._conversation_store = conversation_store_
        self._attachment_service = attachment_service_
        self._title_llm_client = title_llm_client
        self._conversation_search_service = (
            conversation_search_service_
            or ConversationSearchService(conversation_store_)
        )
        self._clock = clock

    def chat(self, request: ChatRequest) -> ChatResponse:
        """Create one assistant reply for the incoming chat message."""

        try:
            resolved_input = self._resolve_request_input(request)
            context = self._build_chat_context(request, resolved_input)
            if self._config.llm_api_key:
                response = self._chat_with_agent(request, context, resolved_input)
            else:
                response = self._chat_with_legacy(request, context, resolved_input)

            self._record_chat_turn(request, response, context, resolved_input)
            return response
        except Exception:
            self._release_failed_request_attachments(request)
            raise

    def stream_chat(self, request: ChatRequest) -> Iterator[ChatStreamEvent]:
        """Stream one assistant reply as structured chat events."""

        def _event_iterator() -> Iterator[ChatStreamEvent]:
            try:
                resolved_input = self._resolve_request_input(request)
                context = self._build_chat_context(request, resolved_input)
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
                    response = yield from self._stream_with_agent(
                        request,
                        context,
                        resolved_input,
                    )
                else:
                    response = yield from self._stream_with_legacy(
                        request,
                        context,
                        resolved_input,
                    )
                self._record_chat_turn(request, response, context, resolved_input)
                yield ChatStreamEvent(
                    event="message.completed",
                    data=response.model_dump(mode="json"),
                )
            except Exception as exc:  # noqa: BLE001 - 流式生成中任何失败都要回报给前端
                # 流式接口无法再退回 HTTP 4xx/5xx，必须以 error 事件收尾，
                # 否则前端 assistant 气泡会永远停留在 pending 状态。
                self._release_failed_request_attachments(request)
                detail = str(exc) or "流式生成失败，请稍后重试。"
                yield ChatStreamEvent(event="error", data={"detail": detail})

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
        query: str | None = None,
    ) -> ConversationListResponse:
        """Return persisted conversations ordered by latest activity."""

        return self._conversation_search_service.list_conversations(
            user_id=user_id,
            limit=limit,
            query=query,
        )

    def get_conversation_messages(
        self,
        conversation_id: str,
        user_id: str | None = None,
    ) -> ConversationMessagesResponse:
        """Return one persisted conversation with its full message history."""

        result = self._conversation_store.get_conversation_messages(
            conversation_id,
            user_id=user_id,
        )
        if result is None:
            raise RuntimeError(f"会话 {conversation_id} 不存在。")
        messages = [
            message.model_copy(
                update={
                    "attachments": self._attachment_service.list_message_attachments(
                        message.message_id
                    )
                }
            )
            for message in result.messages
        ]
        return result.model_copy(update={"messages": messages})

    def delete_conversation(
        self,
        conversation_id: str,
        user_id: str | None = None,
    ) -> None:
        """Delete one persisted conversation owned by the current user."""

        attachment_files = self._attachment_service.list_conversation_attachment_files(
            conversation_id,
            user_id=user_id,
        )
        deleted = self._conversation_store.delete_conversation(
            conversation_id,
            user_id=user_id,
        )
        if not deleted:
            raise RuntimeError(f"会话 {conversation_id} 不存在。")
        self._attachment_service.delete_attachment_files(attachment_files)

    def _chat_with_agent(
        self,
        request: ChatRequest,
        context: _ChatContext,
        resolved_input: _ResolvedRequestInput,
    ) -> ChatResponse:
        """Answer a question through the LangChain agent runtime."""

        _, retrieved_documents = self._get_retrieval_tool().retrieve(
            resolved_input.query_text
        )
        state = self._get_agent_runtime().invoke(
            self._build_agent_input_state(request, resolved_input, retrieved_documents),
            config=self._build_agent_config(context),
        )
        sources = self._extract_sources(state) or self._documents_to_sources(
            retrieved_documents
        )
        answer = self._extract_answer_text(state)
        if not answer:
            answer = "未生成有效回答，请稍后重试。"
        grounding = self._get_grounding_evaluator().evaluate(
            resolved_input.query_text,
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
        resolved_input: _ResolvedRequestInput,
    ) -> ChatResponse:
        """Answer a question through the retrieval-only fallback path."""

        del request
        result = self._legacy_answerer(resolved_input.query_text)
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
        resolved_input: _ResolvedRequestInput,
    ) -> Iterator[ChatStreamEvent]:
        """Stream one LLM-backed assistant turn as chat events."""

        yield self._build_status_event(context, phase="thinking")
        yield self._build_status_event(context, phase="retrieving")
        _, retrieved_documents = self._get_retrieval_tool().retrieve(
            resolved_input.query_text
        )
        full_answer = ""
        latest_sources = self._documents_to_sources(retrieved_documents)
        active_phase = "responding"
        active_tool_name: str | None = None

        yield self._build_status_event(context, phase=active_phase)

        for state in self._get_agent_runtime().stream(
            self._build_agent_input_state(request, resolved_input, retrieved_documents),
            config=self._build_agent_config(context),
            stream_mode="messages",
        ):
            next_status = self._extract_stream_phase(state)
            if next_status is not None:
                next_phase, next_tool_name = next_status
                if next_phase != active_phase or next_tool_name != active_tool_name:
                    active_phase = next_phase
                    active_tool_name = next_tool_name
                    yield self._build_status_event(
                        context,
                        phase=active_phase,
                        tool_name=active_tool_name,
                    )

            latest_sources = self._extract_stream_sources(state) or latest_sources
            delta = self._extract_stream_delta(state, full_answer)
            if not delta:
                continue

            if active_phase != "responding":
                active_phase = "responding"
                active_tool_name = None
                yield self._build_status_event(context, phase=active_phase)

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
            resolved_input.query_text,
            retrieved_documents,
        )

        response = self._build_chat_response(
            context=context,
            answer=full_answer,
            mode="rag+llm",
            sources=latest_sources,
            grounding=grounding,
        )
        return response

    def _stream_with_legacy(
        self,
        request: ChatRequest,
        context: _ChatContext,
        resolved_input: _ResolvedRequestInput,
    ) -> Iterator[ChatStreamEvent]:
        """Stream one retrieval-only assistant turn as chat events."""

        yield self._build_status_event(context, phase="thinking")
        yield self._build_status_event(context, phase="retrieving")
        del request
        result = self._legacy_answerer(resolved_input.query_text)
        yield self._build_status_event(context, phase="responding")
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
        return response

    def _get_agent_runtime(self) -> Any:
        """Build and cache the LangChain runtime used for LLM-backed answers."""

        if self._agent_runtime is None:
            runtime_factory = AgentRuntimeFactory(
                config=self._config,
                model_factory=ChatModelFactory(self._config),
                checkpoint_factory=CheckpointFactory(self._config),
            )
            tools: list[Any] = [
                KnowledgeRetrievalTool().as_tool(),
            ]
            web_tool = WebSearchTool().as_tool()
            if web_tool is not None:
                tools.append(web_tool)
            self._agent_runtime = runtime_factory.build(tools=tools)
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

    def _build_chat_context(
        self,
        request: ChatRequest,
        resolved_input: _ResolvedRequestInput,
    ) -> _ChatContext:
        """Resolve identifiers and storage scope for one chat turn."""

        knowledge_base_id = self._resolve_knowledge_base_id(request)
        conversation_id = request.conversation_id or str(uuid4())
        user_message_id = request.message.message_id or str(uuid4())
        conversation_title = None
        if not request.conversation_id:
            conversation_title = generate_conversation_title(
                resolved_input.title_seed,
                self._title_llm_client if self._config.llm_api_key else None,
            )
        return _ChatContext(
            conversation_id=conversation_id,
            user_message_id=user_message_id,
            assistant_message_id=str(uuid4()),
            knowledge_base_id=knowledge_base_id,
            user_created_at=self._clock(),
            conversation_title=conversation_title,
        )

    def _resolve_request_input(self, request: ChatRequest) -> _ResolvedRequestInput:
        """Load referenced attachments and derive stable text fallbacks."""

        attachments = tuple(
            self._attachment_service.resolve_attachments(
                request.message.attachments,
                user_id=request.user_id,
            )
        )
        query_text = request.message.content or self._build_attachment_query_text(
            attachments
        )
        persisted_content = self._build_persisted_user_content(
            request.message.content,
            attachments,
        )
        title_seed = request.message.content or self._build_attachment_title_seed(
            attachments
        )
        return _ResolvedRequestInput(
            query_text=query_text,
            persisted_content=persisted_content,
            title_seed=title_seed,
            attachments=attachments,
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
        resolved_input: _ResolvedRequestInput,
        retrieved_documents: list[Document],
    ) -> dict[str, Any]:
        """Convert one chat request into a grounded agent input state."""

        return {
            "messages": [
                {
                    "role": request.message.role,
                    "content": self._build_grounded_user_content(
                        resolved_input.query_text,
                        retrieved_documents,
                        resolved_input.attachments,
                    ),
                }
            ]
        }

    def _build_grounded_user_content(
        self,
        question: str,
        retrieved_documents: list[Document],
        attachments: tuple[PreparedAttachment, ...],
    ) -> str | list[dict[str, Any]]:
        """Compose one grounded user message with pre-retrieved context."""

        prompt_text = question
        if retrieved_documents:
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
            prompt_text = "\n".join(lines).strip()

        if not attachments:
            return prompt_text

        content_blocks: list[dict[str, Any]] = [{"type": "text", "text": prompt_text}]
        for attachment in attachments:
            if attachment.content_block is not None:
                content_blocks.append(attachment.content_block)
                continue

            if attachment.extracted_text:
                content_blocks.append(
                    {
                        "type": "text",
                        "text": (
                            f"用户上传附件《{attachment.file_name}》内容如下：\n"
                            f"{attachment.extracted_text}"
                        ),
                    }
                )
                continue

            content_blocks.append({"type": "text", "text": attachment.summary})

        return content_blocks

    def _build_agent_config(self, context: _ChatContext) -> dict[str, Any]:
        """Build the LangGraph config used for one conversation turn."""

        return {"configurable": {"thread_id": context.conversation_id}}

    def _record_chat_turn(
        self,
        request: ChatRequest,
        response: ChatResponse,
        context: _ChatContext,
        resolved_input: _ResolvedRequestInput,
    ) -> None:
        """Persist the user message metadata for later analytics."""

        self._conversation_store.save_turn(
            conversation_id=response.conversation_id,
            user_id=request.user_id,
            knowledge_base_id=response.knowledge_base_id,
            user_message_id=response.message.parent_message_id,
            user_content=resolved_input.persisted_content,
            user_created_at=context.user_created_at,
            assistant_message_id=response.message.message_id,
            assistant_content=response.message.content,
            assistant_created_at=response.message.created_at,
            mode=response.mode,
            sources=response.sources,
            title=context.conversation_title,
            attachment_ids=[
                attachment_ref.attachment_id
                for attachment_ref in request.message.attachments
            ],
            attachment_store_=self._attachment_service.attachment_store,
            attachment_user_id=request.user_id,
            attachment_linked_at=(
                self._clock() if request.message.attachments else None
            ),
        )
        try:
            self._query_log_service.record_question(
                question=resolved_input.persisted_content,
                user_id=request.user_id,
                mode=response.mode,
            )
        except Exception:
            return

    def _release_failed_request_attachments(self, request: ChatRequest) -> None:
        """Best-effort cleanup for attachments left unbound by failed sends."""

        if not request.message.attachments:
            return

        try:
            self._attachment_service.release_unlinked_attachments(
                request.message.attachments,
                user_id=request.user_id,
            )
        except Exception:
            return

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
            source_type=str(metadata.get("source_type", "knowledge_base")),
        )

    def _documents_to_sources(
        self,
        documents: list[Document],
    ) -> list[SourceSnippet]:
        """Convert a list of retrieved documents into API source snippets."""

        return [self._to_source_snippet(document) for document in documents]

    def _build_status_event(
        self,
        context: _ChatContext,
        phase: str,
        tool_name: str | None = None,
    ) -> ChatStreamEvent:
        """Create one stream status event for the current assistant turn."""

        data = {
            "conversation_id": context.conversation_id,
            "message_id": context.assistant_message_id,
            "phase": phase,
            "label": self._build_status_label(phase, tool_name),
        }
        if tool_name:
            data["tool_name"] = tool_name
        return ChatStreamEvent(event="message.status", data=data)

    def _build_status_label(self, phase: str, tool_name: str | None = None) -> str:
        """Return the user-facing label for one stream status phase."""

        if phase == "tool_calling":
            if tool_name:
                return f"正在调用工具 · {tool_name}"
            return "正在调用工具"
        return _STATUS_LABELS.get(phase, "处理中")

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

    def _extract_stream_phase(
        self,
        stream_item: Any,
    ) -> tuple[str, str | None] | None:
        """Infer the visible assistant phase from one streamed runtime item."""

        if not isinstance(stream_item, tuple) or not stream_item:
            return None

        message = stream_item[0]
        metadata = stream_item[1] if len(stream_item) > 1 else None
        node_name = ""
        if isinstance(metadata, dict):
            node_name = str(metadata.get("langgraph_node", "") or "").lower()

        message_type = str(self._get_message_value(message, "type") or "").lower()
        tool_name = self._extract_tool_name(message)
        if "tool" in message_type:
            return "tool_calling", tool_name

        content = self._get_message_value(message, "content")
        has_text = bool(self._flatten_stream_chunk_content(content))
        if tool_name and not has_text:
            return "tool_calling", tool_name
        if node_name and node_name != "model" and not has_text:
            return "tool_calling", tool_name
        if "ai" in message_type and has_text:
            return "responding", None
        return None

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

    def _build_attachment_query_text(
        self,
        attachments: tuple[PreparedAttachment, ...],
    ) -> str:
        """Build one text fallback for attachment-only user turns."""

        detailed_texts = [
            item.extracted_text for item in attachments if item.extracted_text
        ]
        if detailed_texts:
            return truncate_text(
                "\n\n".join(detailed_texts),
                limit=1200,
            )

        return truncate_text(
            "；".join(item.summary for item in attachments),
            limit=240,
        )

    def _build_attachment_title_seed(
        self,
        attachments: tuple[PreparedAttachment, ...],
    ) -> str:
        """Build one title seed when the user sends attachments without text."""

        if not attachments:
            return "新会话"
        first_attachment = attachments[0]
        return truncate_text(
            first_attachment.summary or first_attachment.file_name,
            limit=80,
        )

    def _build_persisted_user_content(
        self,
        content: str,
        attachments: tuple[PreparedAttachment, ...],
    ) -> str:
        """Build the text stored in history for one user turn."""

        parts: list[str] = []
        if content:
            parts.append(content)
        if attachments:
            parts.append("附件：")
            for attachment in attachments:
                parts.append(f"- {attachment.file_name}：{attachment.summary}")
        return truncate_text("\n".join(parts).strip(), limit=1500)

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

    def _extract_tool_name(self, message: Any) -> str | None:
        """Read one tool name from a streamed message when available."""

        for key in ("name", "tool_name"):
            value = self._get_message_value(message, key)
            if isinstance(value, str) and value.strip():
                return value.strip()

        for key in ("tool_call_chunks", "tool_calls"):
            items = self._get_message_value(message, key)
            if not isinstance(items, list):
                continue
            for item in items:
                if isinstance(item, dict):
                    name = item.get("name")
                else:
                    name = getattr(item, "name", None)
                if isinstance(name, str) and name.strip():
                    return name.strip()

        return None


def _build_title_llm_client(config: Settings) -> LLMClient | None:
    """Build the structured-output LLM client used for conversation titles."""

    if not config.llm_api_key:
        return None
    return OpenAILLMClient(
        api_key=config.llm_api_key,
        base_url=config.llm_base_url,
        model=config.llm_model_name,
    )


campus_agent = CampusAgent(title_llm_client=_build_title_llm_client(settings))
