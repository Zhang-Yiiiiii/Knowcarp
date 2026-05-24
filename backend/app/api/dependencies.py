"""Shared FastAPI dependency providers for API route modules."""

import threading

from fastapi import Depends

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


_online_pipeline: RecommendationPipeline | None = None
_online_pipeline_store_id: int | None = None
_online_lock = threading.Lock()


def get_reco_pipeline(store: PostStore = Depends(get_post_store)) -> RecommendationPipeline:
    """Return the online recommendation pipeline backed by the real post store."""

    global _online_pipeline, _online_pipeline_store_id
    store_id = id(store)
    if _online_pipeline is None or _online_pipeline_store_id != store_id:
        with _online_lock:  # 避免并发首请求重复构建帖子向量 / 排序缓存。
            if _online_pipeline is None or _online_pipeline_store_id != store_id:
                _online_pipeline = _build_online_pipeline(store)
                _online_pipeline_store_id = store_id
    return _online_pipeline


def invalidate_reco_pipeline() -> None:
    """清空在线推荐流水线缓存，让下一次请求重新读取帖子库。"""

    global _online_pipeline, _online_pipeline_store_id
    with _online_lock:
        _online_pipeline = None
        _online_pipeline_store_id = None


def _build_online_pipeline(store: PostStore) -> RecommendationPipeline:
    """Build the online recommendation pipeline."""

    from app.reco.online import build_online_pipeline

    return build_online_pipeline(store)
