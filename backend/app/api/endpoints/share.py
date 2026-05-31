"""转发 API — 记录转发行为，查看转发列表。"""
from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_current_user
from app.models.schemas import ShareItem, ShareListResponse
from app.persistence.share_store import ShareStore, share_store
from app.persistence.user_store import UserRow

router = APIRouter(prefix="/share", tags=["转发"])


def _get_share_store() -> ShareStore:
    return share_store


@router.post("/{post_id}", response_model=dict)
def share_post(
    post_id: str,
    current_user: UserRow = Depends(get_current_user),
    store: ShareStore = Depends(_get_share_store),
):
    """转发一篇帖子。"""
    store.share(current_user.id, post_id)
    return {"ok": True}


@router.get("/shares", response_model=ShareListResponse)
def list_shares(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: UserRow = Depends(get_current_user),
    store: ShareStore = Depends(_get_share_store),
):
    """获取我的转发列表。"""
    items = store.get_shares(current_user.id, page=page, page_size=page_size)
    return ShareListResponse(
        items=[ShareItem(post_id=r.post_id, title=r.title, board=r.board, shared_at=r.shared_at)
               for r in items],
        page=page,
        page_size=page_size,
    )
