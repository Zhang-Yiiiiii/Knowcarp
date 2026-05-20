"""Question answering helpers for retrieval-only fallback responses."""

from app.models.schemas import RetrievedAnswer, SourceSnippet
from app.rag.retriever import build_retriever
from app.rag.source_nodes import get_source_node_metadata, get_source_node_text


def answer_question(question: str) -> RetrievedAnswer:
    """Answer a question through retrieval-only fallback.

    Args:
        question: Natural-language question from the user.

    Returns:
        A structured response containing retrieval snippets and a fallback answer.
    """

    nodes = build_retriever().retrieve(question)
    sources = [_to_source_snippet(node) for node in nodes]
    answer = _fallback_answer(sources)
    mode = "retrieval-only"

    return RetrievedAnswer(answer=answer, mode=mode, sources=sources)


def _to_source_snippet(source_node) -> SourceSnippet:
    """Normalize a retrieved node into the public source snippet schema."""

    metadata = get_source_node_metadata(source_node)
    text = get_source_node_text(source_node)

    return SourceSnippet(
        source_path=str(metadata.get("source_path", "")),
        file_name=str(metadata.get("file_name", "")),
        snippet=_truncate_text(text),
        score=getattr(source_node, "score", None),
    )


def _fallback_answer(sources: list[SourceSnippet]) -> str:
    """Compose a Chinese fallback answer from retrieved snippets.

    Args:
        sources: Retrieved source snippets ranked by relevance.

    Returns:
        A user-facing Chinese answer assembled from the top snippets.
    """

    if not sources:
        return "未在知识库中找到可靠答案，请补充更具体的问题或先导入更多校园资料。"

    lines = ["当前未配置在线大模型，以下是检索到的高相关片段："]
    for index, source in enumerate(sources[:3], start=1):
        label = source.file_name or source.source_path or f"片段 {index}"
        lines.append(f"{index}. {label}: {source.snippet}")
    return "\n".join(lines)


def _truncate_text(text: str, limit: int = 240) -> str:
    """Collapse whitespace and truncate long snippets for API responses."""

    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."
