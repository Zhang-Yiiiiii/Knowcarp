"""Shared FastAPI dependency providers for API route modules."""

import threading

from fastapi import Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.jwt import decode_token

from app.agent.campus_agent import CampusAgent, campus_agent
from app.config import settings
from app.persistence.conversation_store import conversation_store
from app.persistence.post_store import PostStore, post_store
from app.persistence.user_store import UserRow, user_store
from app.reco.pipeline import RecommendationPipeline
from app.services.attachment_service import AttachmentService, attachment_service
from app.services.index_service import IndexService, index_service


class PaginationParams:
    """Reusable pagination dependency (ref: fastapi/full-stack-fastapi-template)."""

    def __init__(
        self,
        page: int = Query(1, ge=1, description="页码"),
        page_size: int = Query(
            20, ge=1, le=100, alias="page_size", description="每页条数"
        ),
    ):
        self.page = page
        self.page_size = page_size
        self.offset = (page - 1) * page_size


security = HTTPBearer()


def get_campus_agent() -> CampusAgent:
    """Return the application-level campus agent singleton."""

    return campus_agent


def get_attachment_service() -> AttachmentService:
    """Return the application-level attachment service singleton."""

    return attachment_service


# ---- two-tier auth dependencies ----
# Ref: fastapi-users (UserManager pattern) + minsh30/Auth-RBAC-API (two-level deps)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> UserRow:
    """Decode JWT and load the corresponding user from the database.

    Any authenticated user (user or admin) passes this check.
    Raises 401 if the token is invalid or the user no longer exists.
    Raises 403 if the user account is disabled.
    """
    try:
        payload = decode_token(credentials.credentials)
    except Exception:
        raise HTTPException(status_code=401, detail="无效的认证令牌")

    if payload.get("type") != "access":
        raise HTTPException(status_code=401, detail="请使用 access token")

    user_id_str = payload.get("sub")
    if not user_id_str:
        raise HTTPException(status_code=401, detail="令牌缺少用户标识")

    user = user_store.get_by_id(int(user_id_str))
    if user is None:
        raise HTTPException(status_code=401, detail="用户不存在")

    if user.status != "active":
        raise HTTPException(status_code=403, detail="账户已被禁用")

    return user


def get_current_admin(
    current_user: UserRow = Depends(get_current_user),
) -> UserRow:
    """Require the current user to have the 'admin' role.

    Layers on top of get_current_user — no need to re-decode the JWT.
    Ref: minsh30/Auth-RBAC-API (admin dependency wraps user dependency)
    """
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return current_user


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        HTTPBearer(auto_error=False)
    ),
) -> UserRow | None:
    """Like get_current_user but returns None for unauthenticated requests.

    Used by read endpoints that support both visitor and logged-in modes
    (e.g. GET /posts/{id} — optional auth for liked_by_me).
    """
    if credentials is None:
        return None
    try:
        payload = decode_token(credentials.credentials)
    except Exception:
        return None

    if payload.get("type") != "access":
        return None

    user_id_str = payload.get("sub")
    if not user_id_str:
        return None

    user = user_store.get_by_id(int(user_id_str))
    if user is None or user.status != "active":
        return None

    return user


def get_index_service() -> IndexService:
    """Return the index service singleton used by knowledge routes."""

    return index_service


def get_post_store() -> PostStore:
    """Return the post store singleton used by post feed routes."""

    return post_store


def get_index_service() -> IndexService:
    """Return the index service singleton used by knowledge routes."""

    return index_service


def get_post_store() -> PostStore:
    """Return the post store singleton used by post feed routes."""

    return post_store


_online_pipeline: RecommendationPipeline | None = None
_online_pipeline_store_id: int | None = None
_online_lock = threading.Lock()
_llm_client = None
_llm_client_lock = threading.Lock()
_pipeline = None
_pipeline_lock = threading.Lock()
_post_review_service = None
_post_review_service_lock = threading.Lock()


def get_reco_pipeline(
    store: PostStore = Depends(get_post_store),
) -> RecommendationPipeline:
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


_voice_client = None
_voice_client_lock = threading.Lock()


def get_voice_client():
    """返回应用级 VoiceClient 单例（OpenAI-compat 实现）。

    凭据未配置时抛 HTTPException(503)，端点据此给前端友好提示。
    测试可通过 dependency_overrides 注入 FakeVoiceClient。
    """

    from app.llm.voice_client import VoiceConfigError, build_voice_client

    global _voice_client
    if _voice_client is None:
        with _voice_client_lock:
            if _voice_client is None:
                try:
                    _voice_client = build_voice_client(settings)
                except VoiceConfigError as exc:
                    raise HTTPException(status_code=503, detail=str(exc)) from exc
    return _voice_client


_local_voice_client = None
_local_voice_client_lock = threading.Lock()


def get_local_voice_client():
    """返回应用级离线 VoiceClient 单例（whisper.cpp + piper）。

    二进制 / 模型路径未配置时抛 HTTPException(503)，提示先跑安装脚本。
    测试可通过 dependency_overrides 注入 FakeVoiceClient。
    """

    from app.llm.voice_client import VoiceConfigError, build_local_voice_client

    global _local_voice_client
    if _local_voice_client is None:
        with _local_voice_client_lock:
            if _local_voice_client is None:
                try:
                    _local_voice_client = build_local_voice_client(settings)
                except VoiceConfigError as exc:
                    raise HTTPException(status_code=503, detail=str(exc)) from exc
    return _local_voice_client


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


def _build_online_pipeline(store: PostStore) -> RecommendationPipeline:
    """Build the online recommendation pipeline."""

    from app.reco.online import build_online_pipeline

    return build_online_pipeline(store)


def get_knowledge_store():
    """返回知识库条目 store 单例（懒导入避开循环依赖）。"""

    from app.persistence.knowledge_store import knowledge_entry_store

    return knowledge_entry_store


def get_post_review_store():
    """返回帖子审核记录 store 单例。"""

    from app.persistence.post_review_store import post_review_store

    return post_review_store


def get_knowledge_ingestor():
    """返回 approved 条目入库协调器单例。"""

    from app.services.knowledge_ingest import knowledge_ingestor

    return knowledge_ingestor


def get_post_review_service():
    """返回应用级 PostReviewService 单例。

    Service 上挂着运行时状态（last_run_at / last_summary / running），lifespan
    后台任务和 status endpoint 必须共享同一实例才能看到一致的状态——所以这里
    用 lazy singleton 而不是每次请求新建。LLM 客户端复用应用级单例。
    测试可通过 dependency_overrides 注入用 FakeLLMClient 的服务。
    """

    from app.services.post_review import (
        DEFAULT_REVIEW_INTERVAL_SECONDS,
        PostReviewService,
    )

    global _post_review_service
    if _post_review_service is None:
        with _post_review_service_lock:
            if _post_review_service is None:
                _post_review_service = PostReviewService(
                    llm_client=get_llm_client(),
                    post_store=post_store,
                    review_store=get_post_review_store(),
                    entry_store=get_knowledge_store(),
                    interval_seconds=DEFAULT_REVIEW_INTERVAL_SECONDS,
                )
    return _post_review_service
