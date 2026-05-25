"""Shared FastAPI dependency providers for API route modules."""

import os
import threading

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.jwt import decode_token

from app.agent.campus_agent import CampusAgent, campus_agent
from app.config import settings
from app.persistence.conversation_store import conversation_store
from app.reco.pipeline import RecommendationPipeline
from app.services.index_service import IndexService, index_service


security = HTTPBearer()


def get_campus_agent() -> CampusAgent:
    """Return the application-level campus agent singleton."""

    return campus_agent


def get_current_admin(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> dict:
    try:
        payload = decode_token(credentials.credentials)
    except Exception:
        raise HTTPException(status_code=401, detail="无效的认证令牌")
    if payload.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return payload


def get_index_service() -> IndexService:
    """Return the index service singleton used by knowledge routes."""

    return index_service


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


_llm_client = None
_llm_client_lock = threading.Lock()
_pipeline = None
_pipeline_lock = threading.Lock()


def get_llm_client():
    """返回应用级 LLMClient 单例（OpenAI-compat 实现）。

    测试可通过 dependency_overrides 注入 FakeLLMClient。
    未来要加缓存/重试时，包装一层装饰器返回即可（不动业务代码）。
    """

    from app.llm.llm_client import OpenAILLMClient

    global _llm_client
    if _llm_client is None:
        with _llm_client_lock:
            if _llm_client is None:
                if not settings.llm_api_key:
                    raise RuntimeError(
                        "LLM_API_KEY 未配置；排行榜 LLM pipeline 需要 LLM 凭据。"
                    )
                _llm_client = OpenAILLMClient(
                    api_key=settings.llm_api_key,
                    base_url=settings.llm_base_url,
                    model=settings.llm_model_name,
                )
    return _llm_client


def get_snapshot_store():
    """返回应用级 SnapshotStore 单例（懒导入避开循环依赖）。"""

    from app.persistence.snapshot_store import snapshot_store

    return snapshot_store


def get_leaderboard_pipeline():
    """返回应用级 LeaderboardPipeline 单例，供背景任务使用。"""

    from app.reco.pipeline_llm import LeaderboardPipeline
    from app.reco.tag_vocabulary import tag_vocabulary_store

    global _pipeline
    if _pipeline is None:
        with _pipeline_lock:
            if _pipeline is None:
                _pipeline = LeaderboardPipeline(
                    llm=get_llm_client(),
                    conversation_store=conversation_store,
                    snapshot_store=get_snapshot_store(),
                    vocabulary_store=tag_vocabulary_store,
                )
    return _pipeline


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
