"""Application-level agent that orchestrates QA requests."""

from __future__ import annotations

from typing import Any, Callable
from uuid import uuid4

from langchain_core.documents import Document

from app.agent.runtime import AgentRuntimeFactory, CheckpointFactory
from app.agent.tools import KnowledgeRetrievalTool
from app.config import Settings, settings
from app.llm import ChatModelFactory
from app.models.schemas import (
    HotQuestionResponse,
    QuestionRequest,
    QuestionResponse,
    SourceSnippet,
)
from app.rag.answering import answer_question
from app.services.query_log import QueryLogService, query_log_service


class CampusAgent:
    """Coordinate answering requests and query log persistence."""

    def __init__(
        self,
        config: Settings = settings,
        query_log_service_: QueryLogService = query_log_service,
        legacy_answerer: Callable[[str], QuestionResponse] = answer_question,
        agent_runtime: Any | None = None,
    ) -> None:
        """Store the dependencies used to answer campus questions.

        Args:
            config: Runtime settings loaded from environment variables.
            query_log_service_: Service that persists question metadata.
            legacy_answerer: Existing LlamaIndex-based answer function.
            agent_runtime: Optional prebuilt runtime for tests or overrides.
        """

        self._config = config
        self._query_log_service = query_log_service_
        self._legacy_answerer = legacy_answerer
        self._agent_runtime = agent_runtime

    def answer(self, request: QuestionRequest) -> QuestionResponse:
        """Answer a user question and persist the query metadata.

        Args:
            request: User question payload from the CLI or HTTP layer.

        Returns:
            The final question response assembled by the RAG layer.
        """

        if self._config.llm_api_key:
            response = self._answer_with_agent(request)
        else:
            response = self._legacy_answerer(request.question)

        self._query_log_service.record_question(
            question=request.question,
            user_id=request.user_id,
            mode=response.mode,
        )
        return response

    def hot_questions(self, limit: int = 10) -> HotQuestionResponse:
        """Return the most frequently asked questions from the query log.

        Args:
            limit: Maximum number of hot-question items to return.

        Returns:
            A response object containing the ranked hot questions.
        """

        return HotQuestionResponse(
            items=self._query_log_service.top_questions(limit=limit)
        )

    def _answer_with_agent(self, request: QuestionRequest) -> QuestionResponse:
        """Answer a question through the LangChain agent runtime."""

        state = self._get_agent_runtime().invoke(
            {"messages": [{"role": "user", "content": request.question}]},
            config={"configurable": {"thread_id": self._resolve_thread_id(request)}},
        )
        sources = self._extract_sources(state)
        answer = self._extract_answer_text(state)
        if not answer:
            answer = "未生成有效回答，请稍后重试。"

        return QuestionResponse(
            question=request.question,
            answer=answer,
            mode="rag+llm",
            sources=sources,
        )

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

    def _resolve_thread_id(self, request: QuestionRequest) -> str:
        """Return a stable checkpoint thread id for one user request."""

        if request.user_id and request.user_id.strip():
            return request.user_id.strip()
        return str(uuid4())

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
            snippet=self._truncate_text(document.page_content),
            score=score_value,
        )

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

    def _truncate_text(self, text: str, limit: int = 240) -> str:
        """Collapse whitespace and truncate long snippets for API responses."""

        compact = " ".join(text.split())
        if len(compact) <= limit:
            return compact
        return compact[: limit - 3] + "..."


campus_agent = CampusAgent()
