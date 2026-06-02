"""Tests for settings configuration behavior."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import DEFAULT_AGENT_SYSTEM_PROMPT
from app.config import Settings


def test_settings_use_canonical_llm_fields_for_legacy_access(monkeypatch) -> None:
    """Expose canonical LLM settings through legacy OpenAI-compatible accessors."""

    monkeypatch.setenv("LLM_MODEL", "gpt-5-nano")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.com/v1")

    config = Settings(_env_file=None)

    assert config.llm_model_name == "gpt-5-nano"
    assert config.openai_model == config.llm_model_name
    assert config.openai_api_key == config.llm_api_key
    assert config.openai_base_url == config.llm_base_url


def test_settings_keep_agent_prompt_out_of_env(monkeypatch) -> None:
    """Ignore AGENT_SYSTEM_PROMPT in env and rely on the code default."""

    monkeypatch.setenv("AGENT_SYSTEM_PROMPT", "override prompt")

    config = Settings(_env_file=None)

    assert config.agent_system_prompt == DEFAULT_AGENT_SYSTEM_PROMPT


def test_settings_parse_cors_origins_into_list(monkeypatch) -> None:
    """Split the comma-separated CORS origins value into a clean list."""

    monkeypatch.setenv(
        "CORS_ALLOW_ORIGINS",
        "http://localhost:5173, http://127.0.0.1:5173 ,",
    )

    config = Settings(_env_file=None)

    assert config.cors_origins == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]


def test_settings_read_dedicated_rag_llm_fields(monkeypatch) -> None:
    """Keep the dedicated RAG judge model settings separate from main LLM."""

    monkeypatch.setenv("LLM_MODEL", "main-model")
    monkeypatch.setenv("LLM_API_KEY", "main-key")
    monkeypatch.setenv("RAG_LLM_MODEL", "rag-model")
    monkeypatch.setenv("RAG_LLM_API_KEY", "rag-key")
    monkeypatch.setenv("RAG_LLM_BASE_URL", "https://rag.example.com/v1")

    config = Settings(_env_file=None)

    assert config.llm_model_name == "main-model"
    assert config.llm_api_key == "main-key"
    assert config.rag_llm_model_name == "rag-model"
    assert config.rag_llm_api_key == "rag-key"
    assert config.rag_llm_base_url == "https://rag.example.com/v1"


def test_settings_provide_default_cors_origins() -> None:
    """Expose the local Vite dev server origins as the CORS default."""

    config = Settings(_env_file=None)

    assert "http://localhost:5173" in config.cors_origins
