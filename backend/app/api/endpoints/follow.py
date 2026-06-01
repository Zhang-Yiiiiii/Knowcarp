"""关注/取关 API — 关注者与粉丝列表。"""
import dataclasses
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import get_current_user
from app.models.schemas import FollowItem, FollowListResponse, FollowStatusResponse
from app.persistence.follow_store import FollowStore, follow_store
from app.persistence.user_store import UserRow

router = APIRouter(prefix="/social", tags=["社交"])


def _get_follow_store() -> FollowStore:
    return follow_store


@router.post("/follow/{target_user_id}", response_model=dict)
def follow_user(
    target_user_id: int,
    current_user: UserRow = Depends(get_current_user),
    store: FollowStore = Depends(_get_follow_store),
):
    """关注一个用户。"""
    if current_user.status != "active":
        raise HTTPException(status_code=403, detail="账户已被禁用")
    if current_user.id == target_user_id:
        raise HTTPException(status_code=400, detail="不能关注自己")
    store.follow(current_user.id, target_user_id)
    return {"ok": True}


@router.delete("/follow/{target_user_id}", response_model=dict)
def unfollow_user(
    target_user_id: int,
    current_user: UserRow = Depends(get_current_user),
    store: FollowStore = Depends(_get_follow_store),
):
    """取消关注一个用户。"""
    store.unfollow(current_user.id, target_user_id)
    return {"ok": True}


@router.get("/following", response_model=FollowListResponse)
def list_following(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: UserRow = Depends(get_current_user),
    store: FollowStore = Depends(_get_follow_store),
):
    """获取我关注的人列表。"""
    items = store.get_following(current_user.id, page=page, page_size=page_size)
    return FollowListResponse(
        items=[FollowItem(**dataclasses.asdict(item)) for item in items],
        page=page,
        page_size=page_size,
    )


@router.get("/followers", response_model=FollowListResponse)
def list_followers(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: UserRow = Depends(get_current_user),
    store: FollowStore = Depends(_get_follow_store),
):
    """获取我的粉丝列表。"""
    items = store.get_followers(current_user.id, page=page, page_size=page_size)
    return FollowListResponse(
        items=[FollowItem(**dataclasses.asdict(item)) for item in items],
        page=page,
        page_size=page_size,
    )


@router.get("/following/{target_user_id}/status", response_model=FollowStatusResponse)
def check_following(
    target_user_id: int,
    current_user: UserRow = Depends(get_current_user),
    store: FollowStore = Depends(_get_follow_store),
):
    """检查我是否关注了某个用户。"""
    return FollowStatusResponse(
        is_following=store.is_following(current_user.id, target_user_id)
    )


@router.get("/user/{user_id}/following", response_model=FollowListResponse)
def list_user_following(
    user_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    store: FollowStore = Depends(_get_follow_store),
):
    """查看某个用户的关注列表（公开）。"""
    items = store.get_following(user_id, page=page, page_size=page_size)
    return FollowListResponse(
        items=[FollowItem(**dataclasses.asdict(item)) for item in items],
        page=page,
        page_size=page_size,
    )


@router.get("/user/{user_id}/followers", response_model=FollowListResponse)
def list_user_followers(
    user_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    store: FollowStore = Depends(_get_follow_store),
):
    """查看某个用户的粉丝列表（公开）。"""
    items = store.get_followers(user_id, page=page, page_size=page_size)
    return FollowListResponse(
        items=[FollowItem(**dataclasses.asdict(item)) for item in items],
        page=page,
        page_size=page_size,
    )
