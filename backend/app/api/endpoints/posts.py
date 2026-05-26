"""Post detail and interaction endpoints for the MVP post module."""

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.dependencies import (
    get_post_review_store,
    get_post_store,
    invalidate_reco_pipeline,
)
from app.models.schemas import (
    PostEventBatchRequest,
    PostEventBatchResponse,
    PostCommentCreateRequest,
    PostCommentInteractionResponse,
    PostCommentListResponse,
    PostCommentResponse,
    PostCreateRequest,
    PostDetailResponse,
    PostInteractionResponse,
)
from app.persistence.post_store import (
    PostCommentInteractionState,
    PostCommentRecord,
    PostInteractionState,
    PostRecord,
    PostStore,
)

router = APIRouter()


@router.post("/posts", response_model=PostDetailResponse, status_code=status.HTTP_201_CREATED)
def create_post(
    payload: PostCreateRequest,
    user_id: str = Query(..., min_length=1, max_length=100),
    store: PostStore = Depends(get_post_store),
) -> PostDetailResponse:
    """发布当前用户的新帖子，标题和正文长度由请求模型校验。"""

    post = store.create_post(
        user_id=user_id,
        board=payload.board,
        title=payload.title,
        content=payload.content,
    )
    invalidate_reco_pipeline()
    return _post_to_response(post)


@router.get("/posts/{post_id}", response_model=PostDetailResponse)
def get_post_detail(
    post_id: str,
    user_id: str | None = Query(default=None, max_length=100),
    store: PostStore = Depends(get_post_store),
    review_store=Depends(get_post_review_store),
) -> PostDetailResponse:
    """返回单帖详情；带上该帖是否「已审核入库」标识，供前端展示特殊样式。"""

    post = store.get_post(post_id, user_id=user_id)
    if post is None:
        raise HTTPException(status_code=404, detail="帖子不存在。")
    return _post_to_response(post, ingested=review_store.has_ingested_post(post_id))


@router.delete("/posts/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_post(
    post_id: str,
    user_id: str = Query(..., min_length=1, max_length=100),
    store: PostStore = Depends(get_post_store),
) -> Response:
    """仅允许作者删除自己的帖子；删除后评论和点赞由 SQLite 级联清理。"""

    result = store.delete_post(post_id, user_id=user_id)
    if result == "missing":
        raise HTTPException(status_code=404, detail="帖子不存在。")
    if result == "forbidden":
        raise HTTPException(status_code=403, detail="只能删除自己发布的帖子。")
    invalidate_reco_pipeline()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/posts/events", response_model=PostEventBatchResponse)
def record_post_events(
    payload: PostEventBatchRequest,
    user_id: str = Query(..., min_length=1, max_length=100),
    store: PostStore = Depends(get_post_store),
) -> PostEventBatchResponse:
    """批量记录帖子曝光、阅读、评论展开和点赞行为，供推荐使用。"""

    accepted_count = store.record_post_events(
        user_id,
        [event.model_dump() for event in payload.events],
    )
    if accepted_count is None:
        raise HTTPException(status_code=404, detail="帖子不存在。")
    return PostEventBatchResponse(accepted_count=accepted_count)


@router.post("/posts/{post_id}/like", response_model=PostInteractionResponse)
def like_post(
    post_id: str,
    user_id: str = Query(..., min_length=1, max_length=100),
    store: PostStore = Depends(get_post_store),
) -> PostInteractionResponse:
    """为当前用户点赞帖子，重复点赞保持幂等。"""

    state = store.like_post(post_id, user_id=user_id)
    if state is None:
        raise HTTPException(status_code=404, detail="帖子不存在。")
    return _interaction_to_response(state)


@router.delete("/posts/{post_id}/like", response_model=PostInteractionResponse)
def unlike_post(
    post_id: str,
    user_id: str = Query(..., min_length=1, max_length=100),
    store: PostStore = Depends(get_post_store),
) -> PostInteractionResponse:
    """取消当前用户对帖子的点赞，未点赞时保持幂等。"""

    state = store.unlike_post(post_id, user_id=user_id)
    if state is None:
        raise HTTPException(status_code=404, detail="帖子不存在。")
    return _interaction_to_response(state)


@router.get("/posts/{post_id}/comments", response_model=PostCommentListResponse)
def list_post_comments(
    post_id: str,
    user_id: str | None = Query(default=None, max_length=100),
    sort: str = Query(default="default", pattern="^(default|latest)$"),
    store: PostStore = Depends(get_post_store),
) -> PostCommentListResponse:
    """返回当前帖子评论区；回复最多一层，供卡片内展开展示。"""

    comments = store.list_comments(post_id, user_id=user_id, sort=sort)
    if comments is None:
        raise HTTPException(status_code=404, detail="帖子不存在。")
    return PostCommentListResponse(
        post_id=post_id,
        sort=sort,  # type: ignore[arg-type]
        items=[_comment_to_response(comment) for comment in comments],
    )


@router.post("/posts/{post_id}/comments", response_model=PostCommentResponse)
def create_post_comment(
    post_id: str,
    payload: PostCommentCreateRequest,
    user_id: str = Query(..., min_length=1, max_length=100),
    store: PostStore = Depends(get_post_store),
) -> PostCommentResponse:
    """发表主评论或回复主评论，回复不支持继续嵌套。"""

    try:
        comment = store.create_comment(
            post_id,
            user_id=user_id,
            content=payload.content,
            parent_comment_id=payload.parent_comment_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if comment is None:
        raise HTTPException(status_code=404, detail="帖子或评论不存在。")
    return _comment_to_response(comment)


@router.post(
    "/posts/{post_id}/comments/{comment_id}/like",
    response_model=PostCommentInteractionResponse,
)
def like_post_comment(
    post_id: str,
    comment_id: str,
    user_id: str = Query(..., min_length=1, max_length=100),
    store: PostStore = Depends(get_post_store),
) -> PostCommentInteractionResponse:
    """为当前用户点赞评论或回复，重复点赞保持幂等。"""

    state = store.like_comment(post_id, comment_id, user_id=user_id)
    if state is None:
        raise HTTPException(status_code=404, detail="帖子或评论不存在。")
    return _comment_interaction_to_response(state)


@router.delete(
    "/posts/{post_id}/comments/{comment_id}/like",
    response_model=PostCommentInteractionResponse,
)
def unlike_post_comment(
    post_id: str,
    comment_id: str,
    user_id: str = Query(..., min_length=1, max_length=100),
    store: PostStore = Depends(get_post_store),
) -> PostCommentInteractionResponse:
    """取消当前用户对评论或回复的点赞，未点赞时保持幂等。"""

    state = store.unlike_comment(post_id, comment_id, user_id=user_id)
    if state is None:
        raise HTTPException(status_code=404, detail="帖子或评论不存在。")
    return _comment_interaction_to_response(state)


def _post_to_response(
    post: PostRecord, *, ingested: bool = False
) -> PostDetailResponse:
    """Convert a store record into the public detail response."""

    return PostDetailResponse(
        post_id=post.post_id,
        title=post.title,
        board=post.board,
        content=post.content,
        author_name=post.author_name,
        author_user_id=post.author_user_id,
        created_at=post.created_at,
        like_count=post.like_count,
        comment_count=post.comment_count,
        liked_by_me=post.liked_by_me,
        ingested=ingested,
    )


def _interaction_to_response(state: PostInteractionState) -> PostInteractionResponse:
    """Convert latest interaction state into the public response."""

    return PostInteractionResponse(
        post_id=state.post_id,
        like_count=state.like_count,
        comment_count=state.comment_count,
        liked_by_me=state.liked_by_me,
    )


def _comment_to_response(comment: PostCommentRecord) -> PostCommentResponse:
    """Convert a comment record into the public response."""

    return PostCommentResponse(
        comment_id=comment.comment_id,
        post_id=comment.post_id,
        parent_comment_id=comment.parent_comment_id,
        author_name=comment.author_name,
        content=comment.content,
        created_at=comment.created_at,
        like_count=comment.like_count,
        liked_by_me=comment.liked_by_me,
        reply_count=comment.reply_count,
        replies=[_comment_to_response(reply) for reply in comment.replies],
        post_comment_count=comment.post_comment_count,
        featured=comment.featured,
    )


def _comment_interaction_to_response(
    state: PostCommentInteractionState,
) -> PostCommentInteractionResponse:
    """Convert latest comment interaction state into the public response."""

    return PostCommentInteractionResponse(
        comment_id=state.comment_id,
        post_id=state.post_id,
        like_count=state.like_count,
        liked_by_me=state.liked_by_me,
    )
