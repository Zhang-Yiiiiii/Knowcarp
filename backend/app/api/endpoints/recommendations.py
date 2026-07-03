"""Recommendation endpoints backed by the online recommendation pipeline."""

from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import (
    get_post_review_store,
    get_post_store,
    get_reco_pipeline,
)
from app.models.schemas import RecoItemModel, RecommendationResponse
from app.persistence.post_store import PostStore
from app.reco.pipeline import RecommendationPipeline

router = APIRouter()


@router.get("/reco/recommendations", response_model=RecommendationResponse)
def get_recommendations(
    user_id: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=10, ge=1, le=50),
    scene: Literal["feed"] = Query(default="feed"),
    sort: Literal["recommended", "hot", "latest"] = Query(default="recommended"),
    disable_consumed_filter: bool = Query(default=False),
    store: PostStore = Depends(get_post_store),
    pipeline: RecommendationPipeline = Depends(get_reco_pipeline),
    review_store=Depends(get_post_review_store),
) -> RecommendationResponse:
    """返回在线推荐帖子流，并补齐帖子详情、用户互动与「是否审核入库」标识。"""

    del scene  # 当前仅支持 feed，保留参数以备扩展
    if sort == "latest":
        posts = store.list_posts(user_id=user_id, limit=limit)
        ingested = review_store.which_posts_ingested([p.post_id for p in posts])
        return RecommendationResponse(
            items=[
                RecoItemModel(
                    post_id=post.post_id,
                    title=post.title,
                    board=post.board,
                    reco_score=0.0,
                    reason="最新发布",
                    content=post.content,
                    author_name=post.author_name,
                    author_user_id=post.author_user_id,
                    like_count=post.like_count,
                    comment_count=post.comment_count,
                    collect_count=post.collect_count,
                    liked_by_me=post.liked_by_me,
                    collected_by_me=post.collected_by_me,
                    created_at=post.created_at,
                    ingested=post.post_id in ingested,
                )
                for post in posts
            ]
        )
    if sort == "hot":
        hot_pairs = store.list_hot_posts(user_id=user_id, limit=limit)
        ingested = review_store.which_posts_ingested([p.post_id for p, _ in hot_pairs])
        return RecommendationResponse(
            items=[
                RecoItemModel(
                    post_id=post.post_id,
                    title=post.title,
                    board=post.board,
                    reco_score=float(hot_score),
                    reason="热门互动",
                    content=post.content,
                    author_name=post.author_name,
                    author_user_id=post.author_user_id,
                    like_count=post.like_count,
                    comment_count=post.comment_count,
                    collect_count=post.collect_count,
                    liked_by_me=post.liked_by_me,
                    collected_by_me=post.collected_by_me,
                    created_at=post.created_at,
                    ingested=post.post_id in ingested,
                )
                for post, hot_score in hot_pairs
            ]
        )

    reco_items = pipeline.recommend(
        user_id or "anonymous",
        top_k=limit,
        filter_consumed=not disable_consumed_filter,
    )
    posts_by_id = {
        item.post_id: store.get_post(item.post_id, user_id=user_id) for item in reco_items
    }
    # 推荐 tab 下不显示用户自己发布的帖子
    if user_id:
        reco_items = [
            item for item in reco_items
            if (post := posts_by_id.get(item.post_id)) is None
            or post.author_user_id != user_id
        ]
    ingested = review_store.which_posts_ingested([i.post_id for i in reco_items])
    return RecommendationResponse(
        items=[
            RecoItemModel(
                post_id=item.post_id,
                title=post.title if post else item.title,
                board=post.board if post else item.board,
                reco_score=item.reco_score,
                reason=item.reason,
                content=post.content if post else None,
                author_name=post.author_name if post else None,
                author_user_id=post.author_user_id if post else None,
                like_count=post.like_count if post else 0,
                comment_count=post.comment_count if post else 0,
                collect_count=post.collect_count if post else 0,
                liked_by_me=post.liked_by_me if post else False,
                collected_by_me=post.collected_by_me if post else False,
                created_at=post.created_at if post else None,
                ingested=item.post_id in ingested,
            )
            for item in reco_items
            for post in [posts_by_id.get(item.post_id)]
        ]
    )
