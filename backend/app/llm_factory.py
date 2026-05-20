"""Compatibility helpers for configured LangChain chat models."""

from langchain_core.language_models import BaseChatModel

from app.config import settings
from app.llm import ChatModelFactory


def build_chat_model() -> BaseChatModel:
    """Create the configured LangChain chat model.

    Returns:
        A LangChain chat model configured from the application settings.
    """

    return ChatModelFactory(settings).build()
