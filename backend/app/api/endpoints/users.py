"""User profile endpoints — own profile, password change, public profiles.

Ref: fastapi-users (Router API), minsh30/Auth-RBAC-API (implementation)
"""

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_current_user
from app.auth.password import verify_password
from app.models.schemas import (
    PasswordChangeRequest,
    UserPublic,
    UserUpdateRequest,
)
from app.persistence.user_store import UserRow, user_store

router = APIRouter(prefix="/users", tags=["用户"])


def _row_to_public(u: UserRow) -> UserPublic:
    return UserPublic(
        id=u.id,
        username=u.username,
        display_name=u.display_name,
        avatar=u.avatar,
        role=u.role,
        created_at=u.created_at,
    )


@router.get("/me", response_model=UserPublic)
def get_my_profile(current_user: UserRow = Depends(get_current_user)) -> UserPublic:
    """Get the current user's full profile."""
    return _row_to_public(current_user)


@router.put("/me", response_model=UserPublic)
def update_my_profile(
    data: UserUpdateRequest,
    current_user: UserRow = Depends(get_current_user),
) -> UserPublic:
    """Update own profile — only display_name, email, avatar, bio are editable."""
    updates = data.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="没有需要更新的字段")
    user_store.update(current_user.id, **updates)
    updated = user_store.get_by_id(current_user.id)
    assert updated is not None
    return _row_to_public(updated)


@router.put("/me/password", status_code=200)
def change_password(
    data: PasswordChangeRequest,
    current_user: UserRow = Depends(get_current_user),
) -> dict:
    """Change password — requires the current password for verification."""
    if not verify_password(data.old_password, current_user.password):
        raise HTTPException(status_code=400, detail="旧密码错误")
    if data.old_password == data.new_password:
        raise HTTPException(status_code=400, detail="新密码不能与旧密码相同")
    user_store.update(current_user.id, password=data.new_password)
    return {"message": "密码已更新"}


@router.get("/{user_id}/public", response_model=UserPublic)
def get_user_public(user_id: int) -> UserPublic:
    """View another user's public profile. No authentication required."""
    user = user_store.get_by_id(user_id)
    if user is None or user.status != "active":
        raise HTTPException(status_code=404, detail="用户不存在")
    return _row_to_public(user)
