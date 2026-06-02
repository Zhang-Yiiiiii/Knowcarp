"""通知 API — 列表、未读计数、标记已读。所有端点需要认证。"""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import get_current_user
from app.models.schemas import (
    NotificationItem,
    NotificationListResponse,
    ReadStatusResponse,
    UnreadCountResponse,
)
from app.persistence.notification_store import NotificationRow, notification_store
from app.persistence.user_store import UserRow, user_store as _user_store

router = APIRouter(prefix="/notifications", tags=["通知"])


def _sender_name(sender_user_id: int) -> str | None:
    """通过 sender_user_id 查询用户昵称，查找失败返回 None。"""
    try:
        user = _user_store.get_by_id(sender_user_id)
        if user is not None:
            return user.display_name or user.username
    except Exception:
        pass
    return None


def _to_item(row: NotificationRow) -> NotificationItem:
    """将 NotificationRow 转为 API 响应格式，附带发送者昵称。"""
    return NotificationItem(
        id=row.id,
        type=row.type,
        title=row.title,
        content=row.content,
        is_read=row.is_read,
        created_at=row.created_at,
        post_id=row.post_id,
        sender_user_id=row.sender_user_id,
        sender_name=_sender_name(row.sender_user_id),
    )


@router.get("", response_model=NotificationListResponse)
def list_notifications(
    type: str | None = Query(default=None, pattern="^(like|collect|comment|system|all)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: UserRow = Depends(get_current_user),
) -> NotificationListResponse:
    """获取当前用户的通知列表，支持按类型过滤和分页。"""
    items = notification_store.get_notifications(
        current_user.id,
        type_filter=type,
        page=page,
        page_size=page_size,
    )
    return NotificationListResponse(
        items=[_to_item(item) for item in items],
        page=page,
        page_size=page_size,
    )


@router.get("/unread-count", response_model=UnreadCountResponse)
def get_unread_count(
    current_user: UserRow = Depends(get_current_user),
) -> UnreadCountResponse:
    """获取当前用户未读通知数量。"""
    count = notification_store.get_unread_count(current_user.id)
    return UnreadCountResponse(unread_count=count)


@router.post("/{notification_id}/read", response_model=ReadStatusResponse)
def mark_read(
    notification_id: int,
    current_user: UserRow = Depends(get_current_user),
) -> ReadStatusResponse:
    """标记单条通知已读。只能操作自己的通知。"""
    ok = notification_store.mark_read(notification_id, current_user.id)
    if not ok:
        raise HTTPException(status_code=404, detail="通知不存在或已读。")
    return ReadStatusResponse(ok=True)


@router.post("/read-all", response_model=ReadStatusResponse)
def mark_all_read(
    type: str | None = Query(default=None, pattern="^(like|collect|comment|system)$"),
    current_user: UserRow = Depends(get_current_user),
) -> ReadStatusResponse:
    """标记当前用户所有通知已读，可选按类型过滤。"""
    notification_store.mark_all_read(current_user.id, type_filter=type)
    return ReadStatusResponse(ok=True)
