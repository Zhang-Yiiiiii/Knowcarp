"""Tests for LangChain chat model factory helpers."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import Settings
from app.llm.chat_model_factory import ChatModelFactory
from app.llm_factory import build_chat_model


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


def test_build_chat_model_uses_global_settings(monkeypatch) -> None:
    """Build a LangChain chat model through the compatibility helper."""

    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "gpt-5-nano")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.com/v1")

    model = build_chat_model()

    assert model is not None
    assert hasattr(model, "invoke")
