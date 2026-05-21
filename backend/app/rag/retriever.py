"""Factory helpers for LlamaIndex retrievers and query engines."""

from typing import Any

from app.config import settings
from app.services.index_service import index_service


def build_retriever() -> Any:
    """Build a retriever backed by the persisted local index.

    Returns:
        A configured LlamaIndex retriever for similarity search.

    Raises:
        RuntimeError: Raised when the persisted index is not available.
    """

    index = index_service.load_index()
    return index.as_retriever(similarity_top_k=settings.similarity_top_k)
