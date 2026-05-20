"""Factories for configured LangChain chat models."""

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.config import Settings


class ChatModelFactory:
    """Build LangChain chat model instances from runtime settings."""

    def __init__(self, config: Settings) -> None:
        """Store the settings required to initialize a chat model.

        Args:
            config: Runtime settings loaded from environment variables.
        """

        self._config = config

    def build(self) -> BaseChatModel:
        """Create the configured LangChain chat model.

        Returns:
            A LangChain chat model instance initialized from the settings.

        Raises:
            RuntimeError: Raised when the API key is not configured.
        """

        if not self._config.llm_api_key:
            raise RuntimeError(
                "未配置 LLM_API_KEY 或 API_KEY，请补充模型访问配置。"
            )

        model_kwargs = {"api_key": self._config.llm_api_key, "temperature": 0}
        if self._config.llm_base_url:
            model_kwargs["base_url"] = self._config.llm_base_url

        return init_chat_model(
            self._config.llm_model_name,
            model_provider=self._config.llm_provider,
            **model_kwargs,
        )