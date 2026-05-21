"""Recommendation endpoints（设计稿 §7.3）。"""

from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_reco_pipeline
from app.models.schemas import RecoItemModel, RecommendationResponse
from app.reco.pipeline import RecommendationPipeline

router = APIRouter()


@router.get("/reco/recommendations", response_model=RecommendationResponse)
def get_recommendations(
    user_id: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=10, ge=1, le=50),
    scene: Literal["feed"] = Query(default="feed"),
    pipeline: RecommendationPipeline = Depends(get_reco_pipeline),
) -> RecommendationResponse:
    """返回该用户的定向帖子推荐；匿名用户（无 user_id）走冷启动兜底。"""

    del scene  # 当前仅支持 feed，保留参数以备扩展
    items = pipeline.recommend(user_id or "", top_k=limit)
    return RecommendationResponse(
        items=[
            RecoItemModel(
                post_id=item.post_id,
                title=item.title,
                board=item.board,
                reco_score=item.reco_score,
                reason=item.reason,
            )
            for item in items
        ]
    )
