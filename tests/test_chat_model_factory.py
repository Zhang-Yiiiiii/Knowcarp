"""Tests for LangChain chat model factory helpers."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import Settings
from app.llm.chat_model_factory import ChatModelFactory


def test_chat_model_factory_builds_langchain_model(monkeypatch) -> None:
    """Build a LangChain chat model from the configured provider settings."""

    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "gpt-5-nano")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.com/v1")

    config = Settings()
    model = ChatModelFactory(config).build()

    assert model is not None
    assert hasattr(model, "invoke")
    assert hasattr(model, "stream")


def test_chat_model_factory_accepts_legacy_env_aliases(monkeypatch) -> None:
    """Build a chat model when only the legacy env aliases are configured."""

    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.setenv("MODEL", "gpt-5-nano")
    monkeypatch.setenv("API_KEY", "test-key")
    monkeypatch.setenv("API_BASE", "https://example.com/v1")

    config = Settings(_env_file=None)
    model = ChatModelFactory(config).build()

    assert model is not None
    assert hasattr(model, "invoke")
    assert hasattr(model, "stream")
    assert config.llm_model_name == "gpt-5-nano"
    assert config.llm_api_key == "test-key"


def test_chat_model_factory_builds_rag_profile(monkeypatch) -> None:
    """Build the dedicated RAG judge model from RAG-specific settings."""

    monkeypatch.setenv("LLM_MODEL", "main-model")
    monkeypatch.setenv("LLM_API_KEY", "main-key")
    monkeypatch.setenv("RAG_LLM_PROVIDER", "openai")
    monkeypatch.setenv("RAG_LLM_MODEL", "rag-model")
    monkeypatch.setenv("RAG_LLM_API_KEY", "rag-key")
    monkeypatch.setenv("RAG_LLM_BASE_URL", "https://rag.example.com/v1")

    config = Settings(_env_file=None)
    model = ChatModelFactory.for_rag(config).build()

    assert model is not None
    assert hasattr(model, "invoke")
    assert hasattr(model, "stream")
