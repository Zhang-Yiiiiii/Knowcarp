"""收藏 API — 收藏/取消收藏帖子，查看收藏列表。"""
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import get_current_user, get_post_store
from app.models.schemas import CollectItem, CollectListResponse
from app.persistence.collect_store import CollectStore, collect_store
from app.persistence.notification_store import notification_store
from app.persistence.post_store import PostStore
from app.persistence.user_store import UserRow

router = APIRouter(prefix="/collect", tags=["收藏"])


def _get_collect_store() -> CollectStore:
    return collect_store


@router.post("/{post_id}", response_model=dict)
def collect_post(
    post_id: str,
    current_user: UserRow = Depends(get_current_user),
    store: CollectStore = Depends(_get_collect_store),
    post_store: PostStore = Depends(get_post_store),
):
    """收藏一篇帖子。"""
    is_new = store.collect(current_user.id, post_id)
    # 首次收藏时创建通知
    if is_new:
        _try_notify_collect(post_store, current_user, post_id)
    post = post_store.get_post(post_id, user_id=str(current_user.id))
    return {
        "ok": True,
        "collect_count": post.collect_count if post else 0,
        "collected_by_me": True,
    }


@router.delete("/{post_id}", response_model=dict)
def uncollect_post(
    post_id: str,
    current_user: UserRow = Depends(get_current_user),
    store: CollectStore = Depends(_get_collect_store),
    post_store: PostStore = Depends(get_post_store),
):
    """取消收藏一篇帖子。"""
    store.uncollect(current_user.id, post_id)
    post = post_store.get_post(post_id, user_id=str(current_user.id))
    return {
        "ok": True,
        "collect_count": post.collect_count if post else 0,
        "collected_by_me": False,
    }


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


# ---- 通知钩子 ----

def _try_notify_collect(
    post_store: PostStore, sender: UserRow, post_id: str
) -> None:
    """收藏成功后创建通知（失败不影响主互动）。"""
    try:
        author_uid = post_store.get_post_author_user_id(post_id)
        if author_uid is None or author_uid == sender.id:
            return
        post = post_store.get_post(post_id, user_id=str(sender.id))
        if post is None:
            return
        sender_name = sender.display_name or sender.username
        notification_store.create(
            recipient_user_id=author_uid,
            sender_user_id=sender.id,
            type="collect",
            post_id=post_id,
            title=f"{sender_name} 收藏了你的帖子",
            content=f'"{post.title}"',
        )
    except Exception:
        pass
