"""Shared text formatting helpers for API responses and prompts."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Sequence
from typing import Any

from langchain_core.documents import Document

RETRIEVED_METADATA_WHITELIST = ("file_name", "source_path", "score")


def truncate_text(text: str, limit: int = 240) -> str:
    """Collapse whitespace and truncate long text for compact output."""

    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."


def whitelist_retrieved_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Keep only the retrieval metadata fields exposed to prompts and sources."""

    filtered: dict[str, Any] = {}
    for key in RETRIEVED_METADATA_WHITELIST:
        value = metadata.get(key)
        if value in (None, ""):
            continue
        if key == "score":
            try:
                filtered[key] = float(value)
            except (TypeError, ValueError):
                continue
            continue
        filtered[key] = str(value)
    return filtered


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
    for index, (metadata, snippets) in enumerate(
        _group_documents_by_source(selected_documents),
        start=1,
    ):
        lines.append(f"Source {index}:")
        if metadata.get("file_name"):
            lines.append(f"file_name: {metadata['file_name']}")
        if metadata.get("source_path"):
            lines.append(f"source_path: {metadata['source_path']}")
        if isinstance(metadata.get("score"), float):
            lines.append(f"score: {metadata['score']:.4f}")
        lines.append("Content:")
        for snippet_index, snippet in enumerate(snippets, start=1):
            lines.append(
                f"[{snippet_index}] "
                f"{truncate_text(snippet, limit=per_document_limit)}"
            )
        lines.append("")
    lines.append("</retrieved_context>")
    return "\n".join(lines).strip()


def _group_documents_by_source(
    documents: Sequence[Document],
) -> list[tuple[dict[str, Any], list[str]]]:
    """Group retrieved snippets by source while preserving retrieval order."""

    grouped: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()

    for document in documents:
        metadata = whitelist_retrieved_metadata(dict(document.metadata or {}))
        source_path = str(metadata.get("source_path", ""))
        file_name = str(metadata.get("file_name", ""))
        key = (source_path, file_name)
        entry = grouped.setdefault(
            key,
            {
                "metadata": {"source_path": source_path, "file_name": file_name},
                "snippets": [],
            },
        )
        score = metadata.get("score")
        current_score = entry["metadata"].get("score")
        if isinstance(score, float) and (
            not isinstance(current_score, float) or score > current_score
        ):
            entry["metadata"]["score"] = score
        entry["snippets"].append(document.page_content)

    return [
        (entry["metadata"], entry["snippets"])
        for entry in grouped.values()
    ]
