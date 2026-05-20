"""Helpers for normalizing retrieved nodes across retrieval backends."""

from __future__ import annotations

import inspect
from typing import Any


def get_source_node(source_node: Any) -> Any:
    """Return the wrapped node object when the backend uses one."""

    return getattr(source_node, "node", source_node)


def get_source_node_metadata(source_node: Any) -> dict[str, Any]:
    """Extract normalized metadata from one retrieved node."""

    node = get_source_node(source_node)
    return dict(getattr(node, "metadata", {}) or {})


def get_source_node_text(source_node: Any) -> str:
    """Extract plain text from one retrieved node."""

    node = get_source_node(source_node)
    get_content = getattr(node, "get_content", None)
    if callable(get_content):
        try:
            signature = inspect.signature(get_content)
        except (TypeError, ValueError):
            return str(get_content())
        if "metadata_mode" in signature.parameters:
            from llama_index.core.schema import MetadataMode

            return str(get_content(metadata_mode=MetadataMode.NONE))
        return str(get_content())

    page_content = getattr(node, "page_content", None)
    if page_content is not None:
        return str(page_content)

    text = getattr(node, "text", None)
    if text is not None:
        return str(text)

    return str(node)
