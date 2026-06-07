"""LangChain tool adapters for campus knowledge retrieval."""

from __future__ import annotations

from typing import Any, Callable

from langchain.tools import tool
from langchain_core.documents import Document
from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field

from app.config import settings
from app.rag.retriever import build_retriever
from app.rag.source_nodes import get_source_node_metadata, get_source_node_text
from app.utils.text_utils import format_retrieved_context
from app.utils.text_utils import whitelist_retrieved_metadata


class KnowledgeRetrievalToolInput(BaseModel):
    """Input schema for the campus knowledge retrieval tool."""

    question: str = Field(min_length=2, max_length=500)


class KnowledgeRetrievalTool:
    """Adapt the current retriever into a LangChain-compatible tool."""

    def __init__(self, retriever_builder: Callable[[], Any] | None = None) -> None:
        """Store the retriever builder used by the tool.

        Args:
            retriever_builder: Optional factory returning the retriever instance.
        """

        self._retriever_builder = retriever_builder or build_retriever

    def retrieve(self, question: str) -> tuple[str, list[Document]]:
        """Retrieve relevant campus knowledge snippets for a question.

        Args:
            question: Natural-language question from the user.

        Returns:
            Serialized retrieval content for the model and raw documents as
            artifacts for the application layer.
        """

        retriever = self._retriever_builder()
        nodes = retriever.retrieve(question)
        documents = [self._to_document(node) for node in nodes]
        return self._serialize_documents(documents), documents

    def as_tool(self) -> BaseTool:
        """Expose the retrieval adapter as a LangChain structured tool.

        Returns:
            A LangChain tool wrapping the retrieval method.
        """

        @tool(
            "retrieve_campus_knowledge",
            args_schema=KnowledgeRetrievalToolInput,
            response_format="content_and_artifact",
        )
        def retrieve_campus_knowledge(question: str) -> tuple[str, list[Document]]:
            """Retrieve relevant snippets from the campus knowledge base."""
            # TODO 当前检索结果直接返回给模型，后续可以考虑增加一些简单的过滤和排序逻辑
            return self.retrieve(question)

        return retrieve_campus_knowledge

    def _to_document(self, source_node: Any) -> Document:
        """Normalize one retrieved node into a LangChain document artifact."""

        metadata = whitelist_retrieved_metadata(get_source_node_metadata(source_node))
        score = getattr(source_node, "score", None)
        if score is not None:
            metadata["score"] = score

        return Document(
            page_content=get_source_node_text(source_node).strip(),
            metadata=metadata,
        )

    def _serialize_documents(self, documents: list[Document]) -> str:
        """Serialize retrieved documents into model-facing context text."""

        return format_retrieved_context(
            documents,
            max_documents=settings.similarity_top_k,
            per_document_limit=1200,
        )
