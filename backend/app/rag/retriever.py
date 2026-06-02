"""Factory helpers for LlamaIndex retrievers and query engines."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import heapq
import math
import re
from typing import Any

from llama_index.core.schema import NodeWithScore

from app.config import settings
from app.rag.source_nodes import get_source_node
from app.rag.source_nodes import get_source_node_metadata
from app.rag.source_nodes import get_source_node_text
from app.services.index_service import index_service

VECTOR_CANDIDATE_MULTIPLIER = 4
BM25_CANDIDATE_MULTIPLIER = 6
MIN_CANDIDATE_COUNT = 16

VECTOR_WEIGHT = 0.55
BM25_WEIGHT = 0.30
RECENCY_WEIGHT = 0.15

BM25_K1 = 1.5
BM25_B = 0.75
RECENCY_HALF_LIFE_DAYS = 365.0
DEFAULT_RECENCY_SCORE = 0.5

_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9]+|[\u4e00-\u9fff]+")
_DATE_DIGIT_PATTERN = re.compile(r"\d+")


@dataclass(slots=True)
class _PreparedNode:
    """Precomputed lexical and time metadata for one indexed node."""

    node: Any
    node_id: str
    token_freq: Counter[str]
    length: int
    published_at: datetime | None


class HybridKnowledgeRetriever:
    """Blend vector similarity, lexical BM25, and recency into one ranking."""

    def __init__(self, index: Any, similarity_top_k: int) -> None:
        self._similarity_top_k = max(similarity_top_k, 1)
        vector_top_k = max(
            self._similarity_top_k * VECTOR_CANDIDATE_MULTIPLIER,
            MIN_CANDIDATE_COUNT,
        )
        self._vector_retriever = index.as_retriever(similarity_top_k=vector_top_k)
        self._prepared_nodes = self._prepare_nodes(index)
        self._prepared_nodes_by_id = {
            prepared.node_id: prepared for prepared in self._prepared_nodes
        }
        self._document_frequency = Counter[str]()
        total_length = 0
        for prepared in self._prepared_nodes:
            self._document_frequency.update(prepared.token_freq.keys())
            total_length += prepared.length
        self._document_count = len(self._prepared_nodes)
        self._avg_doc_length = (
            total_length / self._document_count if self._document_count else 1.0
        )

    def retrieve(self, question: str) -> list[NodeWithScore]:
        """Return the top hybrid-ranked nodes for one natural-language question."""

        vector_nodes = list(self._vector_retriever.retrieve(question))
        vector_scores = self._normalize_scores(
            {
                node_id: float(getattr(source_node, "score", 0) or 0)
                for source_node in vector_nodes
                if (node_id := self._resolve_node_id(source_node))
                in self._prepared_nodes_by_id
            }
        )
        bm25_scores = self._normalize_scores(self._score_bm25(question))
        candidate_ids = set(vector_scores) | set(bm25_scores)
        if not candidate_ids:
            return []

        now = datetime.now(timezone.utc)
        ranked: list[tuple[float, NodeWithScore]] = []
        for node_id in candidate_ids:
            prepared = self._prepared_nodes_by_id[node_id]
            final_score = (
                VECTOR_WEIGHT * vector_scores.get(node_id, 0.0)
                + BM25_WEIGHT * bm25_scores.get(node_id, 0.0)
                + RECENCY_WEIGHT * self._recency_score(prepared.published_at, now)
            )
            ranked.append((final_score, NodeWithScore(node=prepared.node, score=final_score)))

        ranked.sort(key=lambda item: item[0], reverse=True)
        return [node for _, node in ranked[: self._similarity_top_k]]

    def _prepare_nodes(self, index: Any) -> list[_PreparedNode]:
        """Extract the stored nodes and precompute lexical statistics."""

        docstore = getattr(getattr(index, "storage_context", None), "docstore", None)
        docs = getattr(docstore, "docs", {}) or {}
        prepared_nodes: list[_PreparedNode] = []

        for node in docs.values():
            metadata = get_source_node_metadata(node)
            tokens = _tokenize(get_source_node_text(node))
            prepared_nodes.append(
                _PreparedNode(
                    node=node,
                    node_id=self._node_id(node),
                    token_freq=Counter(tokens),
                    length=max(len(tokens), 1),
                    published_at=_parse_metadata_datetime(metadata),
                )
            )

        return prepared_nodes

    def _score_bm25(self, question: str) -> dict[str, float]:
        """Score the full corpus lexically and keep only the best candidates."""

        query_tokens = _tokenize(question)
        if not query_tokens or not self._prepared_nodes:
            return {}

        scores: list[tuple[float, str]] = []
        unique_query_tokens = set(query_tokens)
        for prepared in self._prepared_nodes:
            score = 0.0
            for token in unique_query_tokens:
                term_frequency = prepared.token_freq.get(token, 0)
                if term_frequency <= 0:
                    continue
                document_frequency = self._document_frequency.get(token, 0)
                if document_frequency <= 0:
                    continue
                idf = math.log1p(
                    (self._document_count - document_frequency + 0.5)
                    / (document_frequency + 0.5)
                )
                denominator = term_frequency + BM25_K1 * (
                    1 - BM25_B + BM25_B * prepared.length / self._avg_doc_length
                )
                score += idf * (term_frequency * (BM25_K1 + 1)) / denominator

            if score > 0:
                scores.append((score, prepared.node_id))

        if not scores:
            return {}

        candidate_count = max(
            self._similarity_top_k * BM25_CANDIDATE_MULTIPLIER,
            MIN_CANDIDATE_COUNT,
        )
        top_scores = heapq.nlargest(candidate_count, scores, key=lambda item: item[0])
        return {node_id: score for score, node_id in top_scores}

    def _normalize_scores(self, raw_scores: dict[str, float]) -> dict[str, float]:
        """Normalize scores into a comparable [0, 1] range."""

        cleaned_scores = {
            node_id: max(float(score), 0.0)
            for node_id, score in raw_scores.items()
            if score is not None
        }
        if not cleaned_scores:
            return {}

        max_score = max(cleaned_scores.values())
        if max_score <= 0:
            return {}
        return {
            node_id: score / max_score
            for node_id, score in cleaned_scores.items()
            if score > 0
        }

    def _resolve_node_id(self, source_node: Any) -> str:
        """Extract the canonical node id from a scored retrieval result."""

        return self._node_id(get_source_node(source_node))

    @staticmethod
    def _node_id(node: Any) -> str:
        """Return a stable identifier for one index node."""

        return str(getattr(node, "node_id", getattr(node, "id_", id(node))))

    @staticmethod
    def _recency_score(
        published_at: datetime | None,
        now: datetime,
    ) -> float:
        """Convert a publish timestamp into a bounded recency prior."""

        if published_at is None:
            return DEFAULT_RECENCY_SCORE

        age_seconds = max((now - published_at).total_seconds(), 0.0)
        age_days = age_seconds / 86400.0
        return 0.5 ** (age_days / RECENCY_HALF_LIFE_DAYS)


def _parse_metadata_datetime(metadata: dict[str, Any]) -> datetime | None:
    """Parse the first supported timestamp field in document metadata."""

    for key in ("published_at", "updated_at", "created_at"):
        parsed = _parse_datetime(metadata.get(key))
        if parsed is not None:
            return parsed
    return None


def _parse_datetime(value: object) -> datetime | None:
    """Parse common ISO and Chinese date strings into UTC datetimes."""

    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    text = str(value or "").strip()
    if not text:
        return None

    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        parsed = None
    if parsed is not None:
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    parts = [int(part) for part in _DATE_DIGIT_PATTERN.findall(text)]
    if len(parts) >= 3:
        year, month, day = parts[:3]
    elif len(parts) >= 2:
        year, month = parts[:2]
        day = 1
    else:
        return None

    try:
        return datetime(year, month, day, tzinfo=timezone.utc)
    except ValueError:
        return None


def _tokenize(text: str) -> list[str]:
    """Tokenize mixed Chinese and Latin text into BM25-friendly units."""

    tokens: list[str] = []
    for match in _TOKEN_PATTERN.finditer(text.lower()):
        part = match.group(0)
        if part.isascii():
            tokens.append(part)
            continue
        if len(part) == 1:
            tokens.append(part)
            continue
        tokens.extend(part[index : index + 2] for index in range(len(part) - 1))
    return tokens


def build_retriever() -> Any:
    """Build a retriever backed by the persisted local index.

    Returns:
        A configured hybrid retriever over the persisted local index.

    Raises:
        RuntimeError: Raised when the persisted index is not available.
    """

    index = index_service.load_index()
    return HybridKnowledgeRetriever(index, similarity_top_k=settings.similarity_top_k)
