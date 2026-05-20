"""Tests for retrieval-only fallback answering helpers."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

import app.rag.answering as answering


class _FakeNode:
    """Minimal fake retrieval node used by fallback tests."""

    def __init__(self, text: str, metadata: dict[str, str]) -> None:
        self._text = text
        self.metadata = metadata

    def get_content(self, metadata_mode=None) -> str:
        del metadata_mode
        return self._text


class _FakeSourceNode:
    """Minimal fake scored node wrapper used by fallback tests."""

    def __init__(self, text: str, metadata: dict[str, str], score: float) -> None:
        self.node = _FakeNode(text=text, metadata=metadata)
        self.score = score


class _FakeRetriever:
    """Minimal fake retriever returning fixed scored nodes."""

    def __init__(self, nodes) -> None:
        self._nodes = nodes
        self.questions: list[str] = []

    def retrieve(self, question: str):
        self.questions.append(question)
        return self._nodes


def test_answer_question_always_uses_retrieval_only(monkeypatch) -> None:
    """Keep the legacy fallback on retrieval even when an LLM key exists."""

    fake_retriever = _FakeRetriever(
        [
            _FakeSourceNode(
                text="图书馆借阅区工作日开放到 22:00。",
                metadata={
                    "source_path": "data/raw/campus_guide.md",
                    "file_name": "campus_guide.md",
                },
                score=0.92,
            )
        ]
    )
    monkeypatch.setattr(answering, "build_retriever", lambda: fake_retriever)

    response = answering.answer_question("图书馆几点关门？")

    assert fake_retriever.questions == ["图书馆几点关门？"]
    assert response.mode == "retrieval-only"
    assert response.sources[0].file_name == "campus_guide.md"
    assert "当前未配置在线大模型" in response.answer
