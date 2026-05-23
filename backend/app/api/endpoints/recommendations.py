"""Recommendation endpoints backed by the MVP post store."""

from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_post_store
from app.models.schemas import RecoItemModel, RecommendationResponse
from app.persistence.post_store import PostStore

router = APIRouter()


@router.get("/reco/recommendations", response_model=RecommendationResponse)
def get_recommendations(
    user_id: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=10, ge=1, le=50),
    scene: Literal["feed"] = Query(default="feed"),
    store: PostStore = Depends(get_post_store),
) -> RecommendationResponse:
    """返回帖子信息流；当前 MVP 直接读取最小帖子库。"""

    del scene  # 当前仅支持 feed，保留参数以备扩展
    posts = store.list_posts(user_id=user_id, limit=limit)
    return RecommendationResponse(
        items=[
            RecoItemModel(
                post_id=post.post_id,
                title=post.title,
                board=post.board,
                reco_score=_feed_score(index),
                reason="来自帖子库的校园信息流",
                content=post.content,
                author_name=post.author_name,
                like_count=post.like_count,
                comment_count=post.comment_count,
                liked_by_me=post.liked_by_me,
            )
            for index, post in enumerate(posts)
        ]
    )


def _feed_score(index: int) -> float:
    """Generate a stable display score while the real ranking pipeline is pending."""

    return round(max(0.01, 1.0 - index * 0.01), 6)
