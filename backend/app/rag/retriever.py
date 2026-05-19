"""Factory helpers for LlamaIndex retrievers and query engines."""

from typing import Any

from app.config import settings
from app.llm_factory import build_openai_llm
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


def build_query_engine() -> Any:
    """Build a query engine that uses the configured online LLM.

    Returns:
        A configured LlamaIndex query engine for answer generation.

    Raises:
        RuntimeError: Raised when the online LLM is not configured.
    """

    if not settings.openai_api_key:
        raise RuntimeError("未配置 API_KEY，请改用检索模式或补充配置。")

    index = index_service.load_index()
    llm = build_openai_llm()
    return index.as_query_engine(similarity_top_k=settings.similarity_top_k, llm=llm)
