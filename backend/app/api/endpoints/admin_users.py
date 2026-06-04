"""Admin user management endpoints.

Ref: minsh30/Auth-RBAC-API (admin routes)
"""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import PaginationParams, get_current_admin
from app.models.schemas import AdminUserUpdateRequest, UserListResponse, UserPublic
from app.persistence.user_store import UserRow, user_store

router = APIRouter(prefix="/admin/users", tags=["管理-用户"])


def _row_to_public(u: UserRow) -> UserPublic:
    return UserPublic(
        id=u.id,
        username=u.username,
        display_name=u.display_name,
        avatar=u.avatar,
        role=u.role,
        created_at=u.created_at,
    )


@router.get("", response_model=UserListResponse)
def list_users(
    pagination: PaginationParams = Depends(),
    search: str = Query(default="", description="搜索用户名或显示名"),
    status: str = Query(default="", description="筛选 active / disabled"),
    role: str = Query(default="", description="筛选 user / admin"),
    _admin: UserRow = Depends(get_current_admin),
) -> UserListResponse:
    """Paginated user list with optional search, status and role filters (admin only)."""
    items, total = user_store.list(
        page=pagination.page,
        page_size=pagination.page_size,
        search=search,
        status=status,
        role=role,
    )
    return UserListResponse(
        items=[_row_to_public(u) for u in items],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/{user_id}", response_model=UserPublic)
def get_user_detail(
    user_id: int,
    _admin: UserRow = Depends(get_current_admin),
) -> UserPublic:
    """Get a single user's details (admin only)."""
    user = user_store.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    return _row_to_public(user)


@router.put("/{user_id}", response_model=UserPublic)
def update_user(
    user_id: int,
    data: AdminUserUpdateRequest,
    current_admin: UserRow = Depends(get_current_admin),
) -> UserPublic:
    """Edit user role, status, or display name (admin only)."""
    if user_id == current_admin.id:
        if data.status == "disabled":
            raise HTTPException(status_code=400, detail="不能禁用自己")
        if data.role == "user":
            raise HTTPException(status_code=400, detail="不能降级自己的管理员角色")
    updates = data.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="没有需要更新的字段")
    ok = user_store.update(user_id, **updates)
    if not ok:
        raise HTTPException(status_code=404, detail="用户不存在")
    updated = user_store.get_by_id(user_id)
    assert updated is not None
    return _row_to_public(updated)


@router.delete("/{user_id}", status_code=200)
def disable_user(
    user_id: int,
    current_admin: UserRow = Depends(get_current_admin),
) -> dict:
    """Disable a user (soft delete — admin only)."""
    if user_id == current_admin.id:
        raise HTTPException(status_code=400, detail="不能禁用自己")
    ok = user_store.delete(user_id)
    if not ok:
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"message": "用户已禁用"}
