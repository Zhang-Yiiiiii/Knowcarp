"""浏览记录 API — 记录浏览行为，查看浏览历史。"""
from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_current_user
from app.models.schemas import ViewItem, ViewHistoryResponse
from app.persistence.view_store import ViewStore, view_store
from app.persistence.user_store import UserRow

router = APIRouter(prefix="/view", tags=["浏览"])


def _get_view_store() -> ViewStore:
    return view_store


@router.post("/{post_id}", response_model=dict)
def record_view(
    post_id: str,
    current_user: UserRow = Depends(get_current_user),
    store: ViewStore = Depends(_get_view_store),
):
    """记录一次帖子浏览。"""
    store.record(current_user.id, post_id)
    return {"ok": True}


@router.get("/history", response_model=ViewHistoryResponse)
def get_view_history(
    limit: int = Query(20, ge=1, le=100),
    current_user: UserRow = Depends(get_current_user),
    store: ViewStore = Depends(_get_view_store),
):
    """获取我的浏览历史。"""
    items = store.get_history(current_user.id, limit=limit)
    return ViewHistoryResponse(
        items=[ViewItem(post_id=r.post_id, title=r.title, board=r.board, viewed_at=r.viewed_at)
               for r in items],
    )
