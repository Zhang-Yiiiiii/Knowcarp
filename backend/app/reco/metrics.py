"""推荐流水线的离线评估指标。

所有 ``@k`` 指标都把相关性当作二元的：一个物品对用户要么相关、要么不相关。
这些函数是无外部依赖的纯函数，便于用手算的小例子做单元测试（见 P0 设计）。
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence


def recall_at_k(
    recommended: Sequence[str],
    relevant: Iterable[str],
    k: int,
) -> float:
    """返回 top-k 召回了多少比例的相关项。

    Args:
        recommended: 推荐物品 id，按相关度从高到低排序。
        relevant: 该用户的真实相关物品 id（ground-truth）。
        k: 截断位置，只考察前 k 个推荐。

    Returns:
        ``|top-k ∩ relevant| / |relevant|``；当没有相关项或 k 不为正时返回 0.0。
    """

    relevant_set = set(relevant)
    if k <= 0 or not relevant_set:
        return 0.0

    top_k = set(recommended[:k])
    return len(top_k & relevant_set) / len(relevant_set)


def hit_rate_at_k(
    recommended: Sequence[str],
    relevant: Iterable[str],
    k: int,
) -> float:
    """当 top-k 命中至少一个相关项时返回 1.0。

    Args:
        recommended: 推荐物品 id，按相关度从高到低排序。
        relevant: 该用户的真实相关物品 id。
        k: 截断位置，只考察前 k 个推荐。

    Returns:
        top-k 内有命中返回 1.0，否则返回 0.0。
    """

    relevant_set = set(relevant)
    if k <= 0 or not relevant_set:
        return 0.0

    top_k = set(recommended[:k])
    return 1.0 if top_k & relevant_set else 0.0


def ndcg_at_k(
    recommended: Sequence[str],
    relevant: Iterable[str],
    k: int,
) -> float:
    """返回截断到 rank k 的归一化折损累计增益（NDCG@k）。

    相关性为二元，因此每个命中贡献增益 1，并按 ``1 / log2(rank + 1)`` 折损；
    得分用理想排序（所有相关项排在最前）的 IDCG 归一化。

    Args:
        recommended: 推荐物品 id，按相关度从高到低排序。
        relevant: 该用户的真实相关物品 id。
        k: 截断位置，只考察前 k 个推荐。

    Returns:
        DCG@k 除以 IDCG@k；当不存在理想增益时返回 0.0。
    """

    relevant_set = set(relevant)
    if k <= 0 or not relevant_set:
        return 0.0

    dcg = 0.0
    for rank, item in enumerate(recommended[:k], start=1):
        if item in relevant_set:
            dcg += 1.0 / math.log2(rank + 1)

    ideal_hits = min(k, len(relevant_set))
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    if idcg == 0.0:
        return 0.0
    return dcg / idcg


def coverage(
    recommendations: Sequence[Sequence[str]],
    catalog: Iterable[str],
) -> float:
    """返回所有推荐结果合计覆盖了物品库的多大比例。

    Args:
        recommendations: 每个用户 / 每次请求一份推荐列表。
        catalog: 所有可被推荐的物品 id。

    Returns:
        ``|被推荐的物品 ∩ catalog| / |catalog|``；物品库为空时返回 0.0。
    """

    catalog_set = set(catalog)
    if not catalog_set:
        return 0.0

    recommended_items = {item for items in recommendations for item in items}
    return len(recommended_items & catalog_set) / len(catalog_set)
