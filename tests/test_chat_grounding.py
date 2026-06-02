"""Tests for grounding evaluation and its wiring into CampusAgent."""

from pathlib import Path
import sys
from types import SimpleNamespace

from langchain_core.documents import Document
import app.rag.grounding as grounding

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.agent.campus_agent import CampusAgent
from app.config import Settings
from app.models.schemas import (
    ChatRequest,
    ChatRequestMessage,
    ContributionSuggestion,
    GroundingInfo,
    RetrievedAnswer,
)
from app.rag.grounding import GroundingEvaluator


class _FakeAIMessage:
    """Minimal stand-in for a LangChain AI message."""

    def __init__(self, content: str) -> None:
        self.content = content


class _RecordingChatModel:
    """Chat model that returns a canned payload and records invocations."""

    def __init__(self, content: str) -> None:
        self._content = content
        self.calls: list = []

    def invoke(self, messages):
        self.calls.append(messages)
        return _FakeAIMessage(self._content)


class _ExplodingChatModel:
    """Chat model that fails when invoked, to assert it is not called."""

    def __init__(self) -> None:
        self.calls: list = []

    def invoke(self, messages):
        self.calls.append(messages)
        raise RuntimeError("LLM should not be called for this case.")


def _doc(score: float | None) -> Document:
    metadata = {"file_name": "campus_faq.json"}
    if score is not None:
        metadata["score"] = score
    return Document(page_content="一段与校园相关但不含答案的内容。", metadata=metadata)


def test_low_score_marks_missing_without_calling_llm() -> None:
    """A top score below the floor judges missing and skips the LLM."""

    chat_model = _ExplodingChatModel()
    evaluator = GroundingEvaluator(chat_model=chat_model)

    result = evaluator.evaluate("今年体测是什么时间", [_doc(0.20), _doc(0.10)])

    assert result.answer_found is False
    assert chat_model.calls == []
    assert result.top_score == 0.20
    assert result.contribution_suggestion is not None
    assert "今年体测是什么时间" in result.contribution_suggestion.title
    assert result.contribution_suggestion.board == "general"


def test_llm_judges_answer_found() -> None:
    """When the LLM says found, no contribution suggestion is produced."""

    chat_model = _RecordingChatModel('{"answer_found": true, "post_draft": null}')
    evaluator = GroundingEvaluator(chat_model=chat_model)

    result = evaluator.evaluate("图书馆几点关门", [_doc(0.70)])

    assert result.answer_found is True
    assert result.contribution_suggestion is None
    assert len(chat_model.calls) == 1


def test_llm_judges_missing_with_draft() -> None:
    """A high score but answer-less snippet still yields a missing verdict."""

    chat_model = _RecordingChatModel(
        '{"answer_found": false, "post_draft": '
        '{"title": "下一任校长是谁", "content": "有谁知道吗", "board": "general"}}'
    )
    evaluator = GroundingEvaluator(chat_model=chat_model)

    result = evaluator.evaluate("华南理工大学下一任校长是谁", [_doc(0.60)])

    assert result.answer_found is False
    assert result.contribution_suggestion is not None
    assert result.contribution_suggestion.title == "下一任校长是谁"
    assert result.contribution_suggestion.board == "general"


def test_llm_invalid_board_falls_back_to_general() -> None:
    """An unknown board from the model is normalized to the default board."""

    chat_model = _RecordingChatModel(
        '```json\n{"answer_found": false, "post_draft": '
        '{"title": "游泳馆门票", "content": "多少钱", "board": "sports"}}\n```'
    )
    evaluator = GroundingEvaluator(chat_model=chat_model)

    result = evaluator.evaluate("游泳馆门票多少钱", [_doc(0.50)])

    assert result.answer_found is False
    assert result.contribution_suggestion is not None
    assert result.contribution_suggestion.board == "general"


def test_llm_failure_defaults_to_found() -> None:
    """If judging raises, stay quiet (found) rather than nag the user."""

    evaluator = GroundingEvaluator(chat_model=_ExplodingChatModel())

    result = evaluator.evaluate("一个中等相关度的问题", [_doc(0.55)])

    assert result.answer_found is True
    assert result.contribution_suggestion is None


def test_grounding_evaluator_builds_rag_model_profile(monkeypatch) -> None:
    """Grounding uses the dedicated RAG model profile instead of main LLM."""

    captured: dict[str, object] = {}

    class _FakeFactory:
        @classmethod
        def for_rag(cls, config):
            captured["config"] = config
            return cls()

        def build(self):
            captured["built"] = True
            return _RecordingChatModel(
                '{"answer_found": true, "post_draft": null}'
            )

    monkeypatch.setattr(grounding, "ChatModelFactory", _FakeFactory)
    evaluator = GroundingEvaluator(config=Settings(_env_file=None))

    result = evaluator.evaluate("图书馆几点关门", [_doc(0.7)])

    assert result.answer_found is True
    assert captured == {"config": evaluator._config, "built": True}


class _FakeGroundingEvaluator:
    """Grounding evaluator stub recording its calls for agent wiring tests."""

    def __init__(self, result: GroundingInfo) -> None:
        self._result = result
        self.calls: list[tuple[str, list]] = []

    def evaluate(self, question: str, documents: list) -> GroundingInfo:
        self.calls.append((question, documents))
        return self._result


class _FakeMessage:
    def __init__(self, message_type: str, content: str = "", artifact=None) -> None:
        self.type = message_type
        self.content = content
        self.artifact = artifact


class _FakeRuntime:
    def __init__(self, state: dict) -> None:
        self._state = state

    def invoke(self, state: dict, config: dict | None = None) -> dict:
        return self._state


class _FakeRetrievalTool:
    def __init__(self, documents: list[Document]) -> None:
        self._documents = documents

    def retrieve(self, question: str):
        return "<retrieved_context>stub</retrieved_context>", self._documents


class _FakeQueryLogService:
    def record_question(self, question: str, user_id, mode: str) -> None:
        return None


class _FakeConversationStore:
    def __init__(self) -> None:
        self.saved_turns: list[dict] = []

    def save_turn(self, **kwargs) -> None:
        self.saved_turns.append(kwargs)


def test_agent_attaches_grounding_on_rag_llm_path(monkeypatch) -> None:
    """The rag+llm chat path runs grounding and attaches it to the response."""

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    config = Settings(_env_file=None)
    documents = [
        Document(
            page_content="与体测相关但不含时间的内容。",
            metadata={"file_name": "campus_faq.json", "score": 0.44},
        )
    ]
    grounding = GroundingInfo(
        answer_found=False,
        top_score=0.44,
        contribution_suggestion=ContributionSuggestion(
            title="今年体测是什么时间",
            content="有了解的同学麻烦解答～",
            board="general",
        ),
    )
    evaluator = _FakeGroundingEvaluator(grounding)
    runtime = _FakeRuntime(
        {"messages": [_FakeMessage("ai", content="抱歉，知识库暂无今年体测时间。")]}
    )

    agent = CampusAgent(
        config=config,
        query_log_service_=_FakeQueryLogService(),
        legacy_answerer=lambda _: (_ for _ in ()).throw(AssertionError("no legacy")),
        agent_runtime=runtime,
        retrieval_tool=_FakeRetrievalTool(documents),
        grounding_evaluator=evaluator,
        conversation_store_=_FakeConversationStore(),
    )

    response = agent.chat(
        ChatRequest(message=ChatRequestMessage(content="今年体测是什么时间"))
    )

    assert response.grounding is not None
    assert response.grounding.answer_found is False
    assert response.grounding.contribution_suggestion.title == "今年体测是什么时间"
    assert evaluator.calls[0][0] == "今年体测是什么时间"
    assert evaluator.calls[0][1] == documents


def test_agent_legacy_path_has_no_grounding(monkeypatch) -> None:
    """The retrieval-only fallback path does not emit grounding."""

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)
    config = Settings(_env_file=None)

    agent = CampusAgent(
        config=config,
        query_log_service_=_FakeQueryLogService(),
        legacy_answerer=lambda _: RetrievedAnswer(
            answer="当前未配置在线大模型。",
            mode="retrieval-only",
            sources=[],
        ),
        conversation_store_=_FakeConversationStore(),
    )

    response = agent.chat(
        ChatRequest(message=ChatRequestMessage(content="宿舍门禁时间？"))
    )

    assert response.mode == "retrieval-only"
    assert response.grounding is None
