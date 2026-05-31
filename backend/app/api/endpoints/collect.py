"""收藏 API — 收藏/取消收藏帖子，查看收藏列表。"""
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import get_current_user
from app.models.schemas import CollectItem, CollectListResponse
from app.persistence.collect_store import CollectStore, collect_store
from app.persistence.user_store import UserRow

router = APIRouter(prefix="/collect", tags=["收藏"])


def _get_collect_store() -> CollectStore:
    return collect_store


@router.post("/{post_id}", response_model=dict)
def collect_post(
    post_id: str,
    current_user: UserRow = Depends(get_current_user),
    store: CollectStore = Depends(_get_collect_store),
):
    """收藏一篇帖子。"""
    store.collect(current_user.id, post_id)
    return {"ok": True}


@router.delete("/{post_id}", response_model=dict)
def uncollect_post(
    post_id: str,
    current_user: UserRow = Depends(get_current_user),
    store: CollectStore = Depends(_get_collect_store),
):
    """取消收藏一篇帖子。"""
    store.uncollect(current_user.id, post_id)
    return {"ok": True}


@router.get("/collections", response_model=CollectListResponse)
def list_collections(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: UserRow = Depends(get_current_user),
    store: CollectStore = Depends(_get_collect_store),
):
    """获取我的收藏列表。"""
    items = store.get_collections(current_user.id, page=page, page_size=page_size)
    return CollectListResponse(
        items=[CollectItem(post_id=str(r.post_id), title=r.title, board=r.board,
                          author_user_id=r.author_user_id, collected_at=r.collected_at)
               for r in items],
        page=page,
        page_size=page_size,
    )


@router.get("/{post_id}/status")
def check_collected(
    post_id: str,
    current_user: UserRow = Depends(get_current_user),
    store: CollectStore = Depends(_get_collect_store),
):
    """检查我是否收藏了某篇帖子。"""
    return {"is_collected": store.is_collected(current_user.id, post_id)}
