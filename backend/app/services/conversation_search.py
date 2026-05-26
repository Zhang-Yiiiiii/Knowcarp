"""Hybrid conversation search helpers."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from app.models.schemas import ConversationListResponse
from app.persistence.conversation_store import (
    ConversationSearchCandidate,
    ConversationStore,
)
from app.reco.encoder import BaseTextEncoder, BgeTextEncoder
from app.utils.text_utils import truncate_text

_DEFAULT_SEMANTIC_THRESHOLD = 0.2
_MAX_SEARCH_TEXT_LENGTH = 800
_MIN_CANDIDATES = 40
_MAX_CANDIDATES = 200
_CANDIDATE_MULTIPLIER = 8


class ConversationSearchService:
    """Search persisted conversations with keyword + semantic ranking."""

    def __init__(
        self,
        conversation_store: ConversationStore,
        encoder: BaseTextEncoder | None = None,
        *,
        semantic_threshold: float = _DEFAULT_SEMANTIC_THRESHOLD,
    ) -> None:
        """Store the dependencies required for conversation search."""

        self._conversation_store = conversation_store
        self._encoder = encoder or BgeTextEncoder()
        self._semantic_threshold = semantic_threshold

    def list_conversations(
        self,
        *,
        user_id: str | None = None,
        limit: int = 20,
        query: str | None = None,
    ) -> ConversationListResponse:
        """Return conversations ranked by keyword and semantic relevance."""

        normalized_query = self._normalize_query(query)
        if normalized_query is None:
            return self._conversation_store.list_conversations(
                user_id=user_id,
                limit=limit,
                query=None,
            )

        candidates = self._conversation_store.list_conversation_search_candidates(
            user_id=user_id,
            limit=self._resolve_candidate_limit(limit),
        )
        if not candidates:
            return ConversationListResponse(items=[])

        ranked = self._rank_candidates(normalized_query, candidates)
        return ConversationListResponse(
            items=[candidate.summary for candidate in ranked[:limit]],
        )

    def _rank_candidates(
        self,
        query: str,
        candidates: Sequence[ConversationSearchCandidate],
    ) -> list[ConversationSearchCandidate]:
        """Rank candidate conversations by hybrid relevance."""

        searchable_texts = [
            self._build_searchable_text(candidate)
            for candidate in candidates
        ]
        semantic_scores = self._score_semantic_similarity(query, searchable_texts)
        ranked_items: list[
            tuple[float, float, float, object, ConversationSearchCandidate]
        ] = []

        for candidate, searchable_text, semantic_score in zip(
            candidates,
            searchable_texts,
            semantic_scores,
        ):
            keyword_score = self._score_keyword_match(query, candidate)
            if keyword_score <= 0 and semantic_score < self._semantic_threshold:
                continue
            combined_score = keyword_score + semantic_score
            ranked_items.append(
                (
                    combined_score,
                    keyword_score,
                    semantic_score,
                    candidate.summary.last_message_at,
                    candidate,
                )
            )

        ranked_items.sort(reverse=True)
        return [item[-1] for item in ranked_items]

    def _score_keyword_match(
        self,
        query: str,
        candidate: ConversationSearchCandidate,
    ) -> float:
        """Return a deterministic keyword score for one candidate."""

        normalized_query = query.casefold()
        score = 0.0
        if normalized_query in candidate.summary.title.casefold():
            score += 3.0
        if normalized_query in candidate.summary.last_message_preview.casefold():
            score += 2.0

        body_hits = sum(
            1
            for content in candidate.message_contents
            if normalized_query in content.casefold()
        )
        if body_hits > 0:
            score += 1.0 + min(body_hits, 3) * 0.35
        return score

    def _score_semantic_similarity(
        self,
        query: str,
        searchable_texts: Sequence[str],
    ) -> list[float]:
        """Compute cosine similarity scores for the query and candidates."""

        if not searchable_texts:
            return []

        try:
            vectors = np.asarray(
                self._encoder.encode([query, *searchable_texts]),
                dtype=np.float32,
            )
        except Exception:  # noqa: BLE001 - 编码失败时必须回退到关键词搜索。
            return [0.0] * len(searchable_texts)

        normalized = _l2_normalize(vectors)
        query_vector = normalized[0]
        candidate_vectors = normalized[1:]
        return [float(score) for score in candidate_vectors @ query_vector]

    def _build_searchable_text(self, candidate: ConversationSearchCandidate) -> str:
        """Build one condensed text representation for semantic search."""

        parts = [candidate.summary.title, candidate.summary.last_message_preview]
        for content in candidate.message_contents:
            if content and content not in parts:
                parts.append(content)
        return truncate_text("\n".join(parts), limit=_MAX_SEARCH_TEXT_LENGTH)

    def _normalize_query(self, query: str | None) -> str | None:
        """Normalize optional search text."""

        if query is None:
            return None
        stripped = query.strip()
        return stripped or None

    def _resolve_candidate_limit(self, limit: int) -> int:
        """Choose a bounded candidate pool size for semantic reranking."""

        return min(max(limit * _CANDIDATE_MULTIPLIER, _MIN_CANDIDATES), _MAX_CANDIDATES)


def _l2_normalize(vectors: np.ndarray) -> np.ndarray:
    """Normalize one matrix row-wise for cosine similarity."""

    if vectors.size == 0:
        return vectors
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    return vectors / norms