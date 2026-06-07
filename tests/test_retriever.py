"""Tests for the hybrid RAG retriever."""

from pathlib import Path
import sys
from types import SimpleNamespace

from llama_index.core.schema import NodeWithScore, TextNode

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.rag.retriever import HybridKnowledgeRetriever


class _FakeVectorRetriever:
    """Minimal vector retriever stub returning preset scored nodes."""

    def __init__(self, results: list[NodeWithScore]) -> None:
        self._results = results
        self.questions: list[str] = []

    def retrieve(self, question: str) -> list[NodeWithScore]:
        self.questions.append(question)
        return self._results


class _FakeIndex:
    """Minimal index stub exposing the docstore and vector retriever."""

    def __init__(self, nodes: list[TextNode], results: list[NodeWithScore]) -> None:
        self._vector_retriever = _FakeVectorRetriever(results)
        self.requested_top_ks: list[int] = []
        self.storage_context = SimpleNamespace(
            docstore=SimpleNamespace(docs={node.node_id: node for node in nodes})
        )

    def as_retriever(self, similarity_top_k: int) -> _FakeVectorRetriever:
        self.requested_top_ks.append(similarity_top_k)
        return self._vector_retriever


def _node(
    text: str, *, source_path: str, file_name: str, published_at: str
) -> TextNode:
    return TextNode(
        text=text,
        metadata={
            "source_path": source_path,
            "file_name": file_name,
            "published_at": published_at,
        },
    )


def test_hybrid_retriever_blends_bm25_with_vector_and_time() -> None:
    """A strong lexical hit can outrank a semantically related older snippet."""

    recent_exact = _node(
        "图书馆关门时间是晚上十点，节假日另行通知。",
        source_path="recent.md",
        file_name="recent.md",
        published_at="2026年3月1日",
    )
    older_semantic = _node(
        "图书馆开放安排和借阅规则说明。",
        source_path="old.md",
        file_name="old.md",
        published_at="2022年3月1日",
    )
    index = _FakeIndex(
        [recent_exact, older_semantic],
        [
            NodeWithScore(node=older_semantic, score=0.95),
            NodeWithScore(node=recent_exact, score=0.60),
        ],
    )

    retriever = HybridKnowledgeRetriever(index, similarity_top_k=1)
    results = retriever.retrieve("图书馆关门时间")

    assert index._vector_retriever.questions == ["图书馆关门时间"]
    assert results[0].node.node_id == recent_exact.node_id


def test_hybrid_retriever_prefers_recent_doc_when_relevance_ties() -> None:
    """When vector and lexical signals tie, recency breaks the tie."""

    recent_doc = _node(
        "选课时间安排会在教务系统中公布。",
        source_path="recent.md",
        file_name="recent.md",
        published_at="2026年2月1日",
    )
    older_doc = _node(
        "教务系统会发布选课时间安排通知。",
        source_path="old.md",
        file_name="old.md",
        published_at="2021年2月1日",
    )
    index = _FakeIndex(
        [recent_doc, older_doc],
        [
            NodeWithScore(node=older_doc, score=0.80),
            NodeWithScore(node=recent_doc, score=0.80),
        ],
    )

    retriever = HybridKnowledgeRetriever(index, similarity_top_k=2)
    results = retriever.retrieve("选课时间安排")

    assert [result.node.node_id for result in results] == [
        recent_doc.node_id,
        older_doc.node_id,
    ]
