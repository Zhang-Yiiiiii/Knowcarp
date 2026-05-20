"""Tests for CampusAgent transition behavior."""

from pathlib import Path
import sys

from langchain_core.documents import Document

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.agent.campus_agent import CampusAgent
from app.config import Settings
from app.models.schemas import QuestionRequest, QuestionResponse


class _FakeMessage:
    """Minimal fake message object for agent-state tests."""

    def __init__(
        self,
        message_type: str,
        content: str = "",
        artifact=None,
    ) -> None:
        self.type = message_type
        self.content = content
        self.artifact = artifact


class _FakeRuntime:
    """Minimal fake runtime that records invocations."""

    def __init__(self, state: dict) -> None:
        self._state = state
        self.invocations: list[tuple[dict, dict | None]] = []

    def invoke(self, state: dict, config: dict | None = None) -> dict:
        self.invocations.append((state, config))
        return self._state


class _FakeQueryLogService:
    """Minimal fake query-log service used by tests."""

    def __init__(self) -> None:
        self.records: list[tuple[str, str | None, str]] = []

    def record_question(self, question: str, user_id: str | None, mode: str) -> None:
        self.records.append((question, user_id, mode))

    def top_questions(self, limit: int = 10) -> list:
        del limit
        return []


def test_campus_agent_uses_agent_runtime_when_llm_is_configured(
    monkeypatch,
) -> None:
    """Use the LangChain runtime and extracted tool artifacts when available."""

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    config = Settings(_env_file=None)
    query_log = _FakeQueryLogService()
    runtime = _FakeRuntime(
        {
            "messages": [
                _FakeMessage(
                    message_type="tool",
                    artifact=[
                        Document(
                            page_content="图书馆借阅区工作日开放到 22:00。",
                            metadata={
                                "source_path": "data/raw/campus_guide.md",
                                "file_name": "campus_guide.md",
                                "score": 0.92,
                            },
                        )
                    ],
                ),
                _FakeMessage(
                    message_type="ai",
                    content="图书馆借阅区工作日开放到 22:00。",
                ),
            ]
        }
    )

    def _legacy_answerer(_: str) -> QuestionResponse:
        raise AssertionError("Legacy answerer should not run when LLM is configured.")

    agent = CampusAgent(
        config=config,
        query_log_service_=query_log,
        legacy_answerer=_legacy_answerer,
        agent_runtime=runtime,
    )

    response = agent.answer(QuestionRequest(question="图书馆几点关门？"))

    assert response.answer == "图书馆借阅区工作日开放到 22:00。"
    assert response.mode == "rag+llm"
    assert len(response.sources) == 1
    assert response.sources[0].file_name == "campus_guide.md"
    assert response.sources[0].score == 0.92
    assert runtime.invocations[0][0] == {
        "messages": [{"role": "user", "content": "图书馆几点关门？"}]
    }
    assert runtime.invocations[0][1] is not None
    assert runtime.invocations[0][1]["configurable"]["thread_id"]
    assert query_log.records == [("图书馆几点关门？", None, "rag+llm")]


def test_campus_agent_falls_back_to_legacy_answer_without_llm(
    monkeypatch,
) -> None:
    """Keep the legacy retrieval-only path when no LLM key is configured."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    config = Settings(_env_file=None)
    query_log = _FakeQueryLogService()
    asked_questions: list[str] = []

    def _legacy_answerer(question: str) -> QuestionResponse:
        asked_questions.append(question)
        return QuestionResponse(
            question=question,
            answer="当前未配置在线大模型。",
            mode="retrieval-only",
            sources=[],
        )

    runtime = _FakeRuntime({"messages": []})
    agent = CampusAgent(
        config=config,
        query_log_service_=query_log,
        legacy_answerer=_legacy_answerer,
        agent_runtime=runtime,
    )

    response = agent.answer(
        QuestionRequest(question="宿舍门禁时间是什么时候？", user_id="user-1")
    )

    assert asked_questions == ["宿舍门禁时间是什么时候？"]
    assert response.mode == "retrieval-only"
    assert runtime.invocations == []
    assert query_log.records == [
        ("宿舍门禁时间是什么时候？", "user-1", "retrieval-only")
    ]