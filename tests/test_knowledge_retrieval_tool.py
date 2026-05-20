"""Tests for the knowledge retrieval tool adapter."""

from pathlib import Path
import json
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.agent.tools import KnowledgeRetrievalTool


class _FakeNode:
    """Minimal fake node compatible with the retrieval adapter."""

    def __init__(self, text: str, metadata: dict[str, str]) -> None:
        self._text = text
        self.metadata = metadata

    def get_content(self, metadata_mode=None) -> str:
        del metadata_mode
        return self._text


class _FakeSourceNode:
    """Minimal fake source node with score metadata."""

    def __init__(self, text: str, metadata: dict[str, str], score: float) -> None:
        self.node = _FakeNode(text, metadata)
        self.score = score


class _FakeRetriever:
    """Minimal fake retriever used by unit tests."""

    def __init__(self, nodes: list[_FakeSourceNode]) -> None:
        self._nodes = nodes
        self.questions: list[str] = []

    def retrieve(self, question: str) -> list[_FakeSourceNode]:
        self.questions.append(question)
        return self._nodes


def test_knowledge_retrieval_tool_returns_json_sources() -> None:
    """Normalize retriever output into the tool response payload."""

    retriever = _FakeRetriever(
        [
            _FakeSourceNode(
                text="图书馆借阅区开放时间为 8:00 至 22:00。",
                metadata={
                    "source_path": "data/raw/campus_guide.md",
                    "file_name": "campus_guide.md",
                },
                score=0.91,
            )
        ]
    )
    tool_adapter = KnowledgeRetrievalTool(retriever_builder=lambda: retriever)

    result = json.loads(tool_adapter.retrieve("图书馆借阅区什么时候关门？"))

    assert retriever.questions == ["图书馆借阅区什么时候关门？"]
    assert result["question"] == "图书馆借阅区什么时候关门？"
    assert len(result["sources"]) == 1
    assert result["sources"][0]["file_name"] == "campus_guide.md"


def test_knowledge_retrieval_tool_exposes_langchain_tool() -> None:
    """Expose the adapter through a LangChain structured tool."""

    retriever = _FakeRetriever([])
    tool_adapter = KnowledgeRetrievalTool(retriever_builder=lambda: retriever)
    tool = tool_adapter.as_tool()

    result = json.loads(tool.invoke({"question": "食堂几点关门？"}))

    assert tool.name == "retrieve_campus_knowledge"
    assert result["question"] == "食堂几点关门？"
    assert result["sources"] == []