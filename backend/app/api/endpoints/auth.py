"""Authentication endpoints — register, login, current user.

Ref: minsh30/Auth-RBAC-API (routes/auth.py)
"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.dependencies import get_current_user
from app.auth.jwt import create_access_token, decode_token
from app.auth.password import fake_verify, verify_password
from app.models.schemas import (
    AuthResponse,
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    UserInfoResponse,
    UserPublic,
)
from app.persistence.user_store import UserRow, user_store

router = APIRouter()
security = HTTPBearer()


def _user_to_public(u: UserRow) -> UserPublic:
    return UserPublic(
        id=u.id,
        username=u.username,
        display_name=u.display_name,
        avatar=u.avatar,
        role=u.role,
        created_at=u.created_at,
    )


# ---- register ----

@router.post("/auth/register", response_model=AuthResponse, status_code=201)
def register(data: RegisterRequest) -> AuthResponse:
    """Register a new user account. Auto-login: returns a JWT immediately.

    Checks: username uniqueness, password ≥ 6 chars.
    """
    existing = user_store.get_by_username(data.username)
    if existing:
        raise HTTPException(status_code=409, detail="用户名已被注册")

    try:
        user = user_store.create(
            username=data.username,
            password=data.password,
            display_name=data.display_name or data.username,
        )
    except Exception:
        raise HTTPException(status_code=500, detail="注册失败，请重试")

    token = create_access_token(user.id, user.username, user.role)
    return AuthResponse(access_token=token, user=_user_to_public(user))


# ---- login ----

@router.post("/auth/login")
def login(request: LoginRequest):
    """Login — works for both regular users and the pre-configured admin.

    Lookup order:
      1. Database users table (Phase 2+).
      2. Legacy .env admin credentials (backward compat).

    Security:
      - Timing-safe password comparison (bcrypt + secrets.compare_digest).
      - Fake hash when user not found (anti-enumeration).
    """
    user = user_store.get_by_username(request.username)

    if user is not None:
        # User found in database — verify password
        if not verify_password(request.password, user.password):
            raise HTTPException(status_code=401, detail="用户名或密码错误")
        if user.status != "active":
            raise HTTPException(status_code=403, detail="账户已被禁用，请联系管理员")
        token = create_access_token(user.id, user.username, user.role)
        return AuthResponse(access_token=token, user=_user_to_public(user))

    # ---- legacy admin fallback ----
    from app.auth.admin import verify_admin

    if verify_admin(request.username, request.password):
        # Admin configured in .env — ensure they exist in the users table,
        # then issue a token from the DB record.
        user_store.ensure_admin()
        admin = user_store.get_by_username(request.username)
        if admin is None:
            token = create_access_token(0, request.username, "admin")
            return LoginResponse(access_token=token)
        token = create_access_token(admin.id, admin.username, admin.role)
        return AuthResponse(access_token=token, user=_user_to_public(admin))

    # Neither DB nor legacy admin matched — fake verify for timing defence
    fake_verify()
    raise HTTPException(status_code=401, detail="用户名或密码错误")


# ---- current user ----

@router.get("/auth/me", response_model=UserInfoResponse)
def me(current_user: UserRow = Depends(get_current_user)) -> UserInfoResponse:
    """Return the current authenticated user's info (from JWT + DB)."""
    return UserInfoResponse(
        id=current_user.id,
        username=current_user.username,
        role=current_user.role,
        display_name=current_user.display_name,
        avatar=current_user.avatar,
    )


# Re-export for routes.py
__all__ = ["router"]
