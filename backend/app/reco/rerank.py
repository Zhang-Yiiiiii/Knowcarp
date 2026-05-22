"""重排 / 过滤层（设计稿 §4.5）。

去重 + 过滤已读 + 板块配额多样性。MVP 用简单的配额规则（每板块最多 N 篇），
MMR 列为可选优化。输入候选假定已按 score 降序。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from app.reco.ranking import ScoredCandidate


def dedupe(candidates: Iterable[ScoredCandidate]) -> list[ScoredCandidate]:
    """按 post_id 去重，保留先出现的（分更高的）那个。"""

    seen: set[str] = set()
    result: list[ScoredCandidate] = []
    for candidate in candidates:
        if candidate.post_id in seen:
            continue
        seen.add(candidate.post_id)
        result.append(candidate)
    return result


def filter_excluded(
    candidates: Iterable[ScoredCandidate],
    exclude_post_ids: Iterable[str],
) -> list[ScoredCandidate]:
    """过滤掉 exclude 集合里的帖子（如用户已读 / 已下架）。"""

    excluded = set(exclude_post_ids)
    return [c for c in candidates if c.post_id not in excluded]


def apply_board_quota(
    candidates: Iterable[ScoredCandidate],
    max_per_board: int | None,
) -> list[ScoredCandidate]:
    """每个板块最多保留 max_per_board 篇（保持原有降序）。"""

    candidate_list = list(candidates)
    if max_per_board is None or max_per_board <= 0:
        return candidate_list

    counts: dict[str, int] = defaultdict(int)
    result: list[ScoredCandidate] = []
    for candidate in candidate_list:
        if counts[candidate.board_id] >= max_per_board:
            continue
        counts[candidate.board_id] += 1
        result.append(candidate)
    return result


def rerank(
    candidates: Iterable[ScoredCandidate],
    *,
    exclude_post_ids: Iterable[str] = (),
    max_per_board: int | None = None,
    top_k: int | None = None,
) -> list[ScoredCandidate]:
    """完整重排：去重 → 过滤已读 → 板块配额 → 截断 top_k。

    输入假定已按 score 降序；各步均保持顺序。
    """

    result = dedupe(candidates)
    result = filter_excluded(result, exclude_post_ids)
    result = apply_board_quota(result, max_per_board)
    if top_k is not None:
        result = result[:top_k]
    return result
