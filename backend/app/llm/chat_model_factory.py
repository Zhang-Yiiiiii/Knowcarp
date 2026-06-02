"""Factories for configured LangChain chat models."""

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.config import Settings


class ChatModelFactory:
    """Build LangChain chat model instances from runtime settings."""

    def __init__(
        self,
        config: Settings,
        *,
        provider: str | None = None,
        api_key: str | None = None,
        model_name: str | None = None,
        base_url: str | None = None,
        missing_api_key_message: str | None = None,
    ) -> None:
        """Store the settings required to initialize a chat model.

        Args:
            config: Runtime settings loaded from environment variables.
        """

        self._config = config
        self._provider = provider or config.llm_provider
        self._api_key = api_key or config.llm_api_key
        self._model_name = model_name or config.llm_model_name
        self._base_url = base_url if base_url is not None else config.llm_base_url
        self._missing_api_key_message = (
            missing_api_key_message
            or "未配置 LLM_API_KEY 或 API_KEY，请补充模型访问配置。"
        )

    @classmethod
    def for_rag(cls, config: Settings) -> "ChatModelFactory":
        """Build a factory bound to the dedicated RAG judge settings."""

        return cls(
            config,
            provider=config.rag_llm_provider,
            api_key=config.rag_llm_api_key,
            model_name=config.rag_llm_model_name,
            base_url=config.rag_llm_base_url,
            missing_api_key_message=(
                "未配置 RAG_LLM_API_KEY，请补充 RAG 判定模型访问配置。"
            ),
        )

    def build(self) -> BaseChatModel:
        """Create the configured LangChain chat model.

        Returns:
            A LangChain chat model instance initialized from the settings.

        Raises:
            RuntimeError: Raised when the API key is not configured.
        """

        if not self._api_key:
            raise RuntimeError(self._missing_api_key_message)

        model_kwargs = {"api_key": self._api_key, "temperature": 0}
        if self._base_url:
            model_kwargs["base_url"] = self._base_url

        return init_chat_model(
            self._model_name,
            model_provider=self._provider,
            **model_kwargs,
        )
