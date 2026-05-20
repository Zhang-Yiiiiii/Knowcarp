"""Factories for configured LLM clients."""

from langchain_core.language_models import BaseChatModel
from llama_index.llms.openai import OpenAI

from app.config import settings
from app.llm import ChatModelFactory


def build_openai_llm() -> OpenAI:
    """Create the configured OpenAI-compatible LLM client.

    Returns:
        A LlamaIndex OpenAI client configured from application settings.

    Raises:
        RuntimeError: Raised when the API key is not configured.
    """

    if not settings.openai_api_key:
        raise RuntimeError("未配置 API_KEY，请改用检索模式或补充配置。")

    return OpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        api_base=settings.openai_base_url,
        temperature=0,
    )


def build_chat_model() -> BaseChatModel:
    """Create the configured LangChain chat model.

    Returns:
        A LangChain chat model configured from the application settings.
    """

    return ChatModelFactory(settings).build()
