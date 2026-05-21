"""Shared text formatting helpers for API responses and prompts."""

from __future__ import annotations

from collections.abc import Sequence

from langchain_core.documents import Document


def truncate_text(text: str, limit: int = 240) -> str:
    """Collapse whitespace and truncate long text for compact output."""

    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."


def format_retrieved_context(
    documents: Sequence[Document],
    *,
    max_documents: int,
    per_document_limit: int,
) -> str:
    """Serialize retrieved documents into a bounded prompt context block."""

    selected_documents = list(documents[:max_documents])
    if not selected_documents:
        return (
            "<retrieved_context>\n"
            "No relevant context was retrieved from the campus knowledge base.\n"
            "</retrieved_context>"
        )

    lines = ["<retrieved_context>"]
    for document in selected_documents:
        lines.append(f"Source: {document.metadata}")
        lines.append("Content:")
        lines.append(truncate_text(document.page_content, limit=per_document_limit))
        lines.append("")
    lines.append("</retrieved_context>")
    return "\n".join(lines).strip()
