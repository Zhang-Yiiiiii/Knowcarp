"""Tests for the knowledge retrieval tool adapter."""

from pathlib import Path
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


def test_knowledge_retrieval_tool_returns_content_and_artifact() -> None:
    """Return grouped context plus filtered document artifacts."""

    long_text = "图书馆借阅区开放时间为 8:00 至 22:00。" * 20
    follow_up_text = "节假日开放安排以图书馆最新公告为准。"

    retriever = _FakeRetriever(
        [
            _FakeSourceNode(
                text=long_text,
                metadata={
                    "source_path": "data/raw/campus_guide.md",
                    "file_name": "campus_guide.md",
                    "published_at": "2025年3月1日",
                    "origin_source_path": "private/path",
                },
                score=0.91,
            ),
            _FakeSourceNode(
                text=follow_up_text,
                metadata={
                    "source_path": "data/raw/campus_guide.md",
                    "file_name": "campus_guide.md",
                    "document_kind": "guide",
                },
                score=0.87,
            ),
        ]
    )
    tool_adapter = KnowledgeRetrievalTool(retriever_builder=lambda: retriever)

    content, artifact = tool_adapter.retrieve("图书馆借阅区什么时候关门？")

    assert retriever.questions == ["图书馆借阅区什么时候关门？"]
    assert content.startswith("<retrieved_context>")
    assert long_text in content
    assert follow_up_text in content
    assert content.count("file_name: campus_guide.md") == 1
    assert content.count("source_path: data/raw/campus_guide.md") == 1
    assert "published_at" not in content
    assert "origin_source_path" not in content
    assert len(artifact) == 2
    assert artifact[0].metadata == {
        "source_path": "data/raw/campus_guide.md",
        "file_name": "campus_guide.md",
        "score": 0.91,
    }
    assert artifact[1].metadata == {
        "source_path": "data/raw/campus_guide.md",
        "file_name": "campus_guide.md",
        "score": 0.87,
    }
    assert artifact[0].page_content == long_text


def test_knowledge_retrieval_tool_exposes_langchain_tool() -> None:
    """Expose the adapter through a LangChain content-and-artifact tool."""

    retriever = _FakeRetriever([])
    tool_adapter = KnowledgeRetrievalTool(retriever_builder=lambda: retriever)
    tool = tool_adapter.as_tool()

    assert tool.name == "retrieve_campus_knowledge"
    assert tool.response_format == "content_and_artifact"
