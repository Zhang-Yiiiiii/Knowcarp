"""LangChain tool adapters for campus knowledge retrieval."""

from __future__ import annotations

import json
from typing import Any, Callable

from langchain_core.tools import BaseTool, StructuredTool
from llama_index.core.schema import MetadataMode
from pydantic import BaseModel, Field

from app.models.schemas import SourceSnippet
from app.rag.retriever import build_retriever


class KnowledgeRetrievalToolInput(BaseModel):
    """Input schema for the campus knowledge retrieval tool."""

    question: str = Field(min_length=2, max_length=500)


class KnowledgeRetrievalResult(BaseModel):
    """Structured retrieval result returned by the tool."""

    question: str
    sources: list[SourceSnippet] = Field(default_factory=list)


class KnowledgeRetrievalTool:
    """Adapt the current retriever into a LangChain-compatible tool."""

    def __init__(self, retriever_builder: Callable[[], Any] | None = None) -> None:
        """Store the retriever builder used by the tool.

        Args:
            retriever_builder: Optional factory returning the retriever instance.
        """

        self._retriever_builder = retriever_builder or build_retriever

    def retrieve(self, question: str) -> str:
        """Retrieve relevant campus knowledge snippets for a question.

        Args:
            question: Natural-language question from the user.

        Returns:
            A JSON string containing the normalized retrieval results.
        """

        retriever = self._retriever_builder()
        nodes = retriever.retrieve(question)
        result = KnowledgeRetrievalResult(
            question=question,
            sources=[self._to_source_snippet(node) for node in nodes],
        )
        return json.dumps(result.model_dump(), ensure_ascii=False)

    def as_tool(self) -> BaseTool:
        """Expose the retrieval adapter as a LangChain structured tool.

        Returns:
            A LangChain tool wrapping the retrieval method.
        """

        return StructuredTool.from_function(
            func=self.retrieve,
            name="retrieve_campus_knowledge",
            description=(
                "Retrieve relevant snippets from the campus knowledge base for a "
                "user question."
            ),
            args_schema=KnowledgeRetrievalToolInput,
        )

    def _to_source_snippet(self, source_node: Any) -> SourceSnippet:
        """Normalize one retrieved node into the public source schema."""

        node = getattr(source_node, "node", source_node)
        metadata = getattr(node, "metadata", {}) or {}
        text = node.get_content(metadata_mode=MetadataMode.NONE)

        return SourceSnippet(
            source_path=str(metadata.get("source_path", "")),
            file_name=str(metadata.get("file_name", "")),
            snippet=self._truncate_text(text),
            score=getattr(source_node, "score", None),
        )

    def _truncate_text(self, text: str, limit: int = 240) -> str:
        """Collapse whitespace and trim long snippets for tool output."""

        compact = " ".join(text.split())
        if len(compact) <= limit:
            return compact
        return compact[: limit - 3] + "..."