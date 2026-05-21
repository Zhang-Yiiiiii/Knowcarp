"""Shared FastAPI dependency providers for API route modules."""

from fastapi import HTTPException

from app.agent.campus_agent import CampusAgent, campus_agent
from app.reco.pipeline import RecommendationPipeline
from app.services.index_service import IndexService, index_service


def get_campus_agent() -> CampusAgent:
    """Return the application-level campus agent singleton."""

    return campus_agent


def get_index_service() -> IndexService:
    """Return the index service singleton used by knowledge routes."""

    return index_service


def get_reco_pipeline() -> RecommendationPipeline:
    """Provide the recommendation pipeline.

    生产环境应注入基于真实帖子 / 行为数据的流水线；当前帖子板块后端与
    阅读行为埋点尚未就绪，默认返回 503。测试通过 dependency_overrides 注入
    基于合成数据的流水线，验证端点契约（设计稿 §7.2）。
    """

    raise HTTPException(
        status_code=503,
        detail="推荐服务尚未接入真实数据：帖子板块后端与阅读行为埋点未就绪。",
    )
