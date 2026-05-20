"""Tests for LangChain agent runtime helpers."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.agent.runtime import AgentRuntimeFactory
from app.agent.runtime import CheckpointFactory
from app.config import Settings
from app.llm import ChatModelFactory


def test_agent_runtime_factory_builds_runtime(tmp_path, monkeypatch) -> None:
    """Build a LangChain runtime with model and checkpoint dependencies."""

    checkpoint_path = tmp_path / "state" / "langgraph_checkpoint.sqlite3"
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "gpt-5-nano")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.com/v1")
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(checkpoint_path))

    config = Settings()
    runtime = AgentRuntimeFactory(
        config=config,
        model_factory=ChatModelFactory(config),
        checkpoint_factory=CheckpointFactory(config),
    ).build()

    assert runtime is not None
    assert hasattr(runtime, "invoke")
    assert hasattr(runtime, "stream")
    assert checkpoint_path.exists()