"""Authentication endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.dependencies import get_current_admin
from app.auth.admin import verify_admin
from app.auth.jwt import create_access_token, decode_token
from app.models.schemas import LoginRequest, LoginResponse, UserInfoResponse
from app.persistence.user_store import user_store

router = APIRouter()
security = HTTPBearer()


@router.post("/auth/login", response_model=LoginResponse)
def login(request: LoginRequest) -> LoginResponse:
    """Login — currently admin-only via .env credentials.

    The admin account is synced to the users table on startup
    (ensure_admin), so we can look it up for proper JWT fields.
    """
    if not verify_admin(request.username, request.password):
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    user = user_store.get_by_username(request.username)
    if user is None:
        # Fallback: admin not synced yet — create with sentinel id
        token = create_access_token(user_id=0, username=request.username, role="admin")
    else:
        token = create_access_token(user.id, user.username, user.role)

    return LoginResponse(access_token=token)


@router.get("/auth/me", response_model=UserInfoResponse)
def me(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> UserInfoResponse:
    """Return info about the current authenticated user."""
    try:
        payload = decode_token(credentials.credentials)
    except Exception:
        raise HTTPException(status_code=401, detail="无效的认证令牌")

    user_id = int(payload.get("sub", 0))
    user = user_store.get_by_id(user_id) if user_id else None

    return UserInfoResponse(
        id=user.id if user else 0,
        username=payload.get("username", ""),
        role=payload.get("role", ""),
        display_name=user.display_name if user else "",
        avatar=user.avatar if user else "",
    )


# Re-export for routes.py
__all__ = ["router"]
