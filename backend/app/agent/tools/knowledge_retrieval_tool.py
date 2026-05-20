"""LangChain tool adapters for campus knowledge retrieval."""

from __future__ import annotations

from typing import Any, Callable

from langchain.tools import tool
from langchain_core.documents import Document
from langchain_core.tools import BaseTool
from llama_index.core.schema import MetadataMode
from pydantic import BaseModel, Field

from app.rag.retriever import build_retriever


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

            return self.retrieve(question)

        return retrieve_campus_knowledge

    def _to_document(self, source_node: Any) -> Document:
        """Normalize one retrieved node into a LangChain document artifact."""

        node = getattr(source_node, "node", source_node)
        metadata = dict(getattr(node, "metadata", {}) or {})
        score = getattr(source_node, "score", None)
        if score is not None:
            metadata["score"] = score

        return Document(
            page_content=node.get_content(metadata_mode=MetadataMode.NONE).strip(),
            metadata=metadata,
        )

    def _serialize_documents(self, documents: list[Document]) -> str:
        """Serialize retrieved documents into model-facing context text."""

        if not documents:
            return (
                "<retrieved_context>\n"
                "No relevant context was retrieved from the campus knowledge "
                "base.\n"
                "</retrieved_context>"
            )

        lines = ["<retrieved_context>"]
        for document in documents:
            lines.append(f"Source: {document.metadata}")
            lines.append("Content:")
            lines.append(document.page_content)
            lines.append("")
        lines.append("</retrieved_context>")
        return "\n".join(lines).strip()
