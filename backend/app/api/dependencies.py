"""Shared FastAPI dependency providers for API route modules."""

import os
import threading

from fastapi import HTTPException

from app.agent.campus_agent import CampusAgent, campus_agent
from app.persistence.post_store import PostStore, post_store
from app.reco.pipeline import RecommendationPipeline
from app.services.index_service import IndexService, index_service


def get_campus_agent() -> CampusAgent:
    """Return the application-level campus agent singleton."""

    return campus_agent


def get_index_service() -> IndexService:
    """Return the index service singleton used by knowledge routes."""

    return index_service


def get_post_store() -> PostStore:
    """Return the post store singleton used by post feed routes."""

    return post_store


_demo_pipeline: RecommendationPipeline | None = None
_demo_lock = threading.Lock()


def get_reco_pipeline() -> RecommendationPipeline:
    """Provide the recommendation pipeline.

    生产环境应注入基于真实帖子 / 行为数据的流水线（见
    docs/reco-integration-contract.md）。当前帖子板块后端未就绪：

    - 若设置了环境变量 ``RECO_BGE_MODEL_PATH``，进入**演示模式**：用合成数据 +
      真实 bge 构造流水线（仅供 demo / 联调，结果基于合成数据，**非真实推荐**）。
    - 否则返回 503。

    测试通过 dependency_overrides 注入合成流水线验证端点契约（§7.2）。
    """

    bge_path = os.environ.get("RECO_BGE_MODEL_PATH")
    if not bge_path:
        raise HTTPException(
            status_code=503,
            detail="推荐服务尚未接入真实数据：帖子板块后端与阅读行为埋点未就绪。",
        )

    global _demo_pipeline
    if _demo_pipeline is None:
        with _demo_lock:  # 双检锁：避免并发首请求重复加载 bge
            if _demo_pipeline is None:
                _demo_pipeline = _build_demo_pipeline(bge_path)
    return _demo_pipeline


def _build_demo_pipeline(bge_path: str) -> RecommendationPipeline:
    """演示模式：用合成数据 + 真实 bge 构造推荐流水线（结果非真实数据）。"""

    from app.reco.data_sim import SyntheticDataGenerator
    from app.reco.encoder import BgeTextEncoder
    from app.reco.recall import PopularityRecall, VectorRecall
    from app.reco.repository import DatasetBehaviorRepository, InMemoryPostRepository

    dataset = SyntheticDataGenerator(seed=42).generate()
    encoder = BgeTextEncoder(model_path=bge_path)
    recallers = {
        "vector": VectorRecall(encoder=encoder, dataset=dataset),
        "popularity": PopularityRecall(dataset),
    }
    return RecommendationPipeline(
        recallers,
        InMemoryPostRepository(dataset.posts),
        DatasetBehaviorRepository(dataset),
        max_per_board=3,
    )
