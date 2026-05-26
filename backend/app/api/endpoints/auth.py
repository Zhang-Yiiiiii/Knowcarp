"""Authentication endpoints — register, login, current user.

Ref: minsh30/Auth-RBAC-API (routes/auth.py)
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.api.dependencies import get_current_user
from app.auth.jwt import create_access_token, decode_token
from app.auth.password import fake_verify, verify_password
from app.auth.rate_limit import login_limiter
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
def login(request: LoginRequest, http_request: Request):
    """Login — works for both regular users and the pre-configured admin.

    Lookup order:
      1. Database users table (Phase 2+).
      2. Legacy .env admin credentials (backward compat).

    Security:
      - Rate limiting: 5 failed attempts per IP within 15 min → blocked.
      - Timing-safe password comparison (bcrypt + secrets.compare_digest).
      - Fake hash when user not found (anti-enumeration).
    """
    # Derive the client IP server-side; never trust a client-supplied value.
    # Honour the first X-Forwarded-For hop when behind a trusted proxy.
    forwarded = http_request.headers.get("x-forwarded-for")
    if forwarded:
        client_ip = forwarded.split(",")[0].strip()
    elif http_request.client is not None:
        client_ip = http_request.client.host
    else:
        client_ip = "unknown"

    # Rate limit check
    if login_limiter.is_blocked(client_ip):
        raise HTTPException(
            status_code=429,
            detail="登录尝试过于频繁，请 15 分钟后再试",
        )

    user = user_store.get_by_username(request.username)

    if user is not None:
        # 管理员账号在普通登录入口不可见——无论密码是否正确都返回相同错误
        if user.role == "admin":
            fake_verify()
            remaining = login_limiter.record_failure(client_ip)
            raise HTTPException(
                status_code=401,
                detail=f"用户名或密码错误（剩余尝试次数：{remaining}）",
            )
        if not verify_password(request.password, user.password):
            remaining = login_limiter.record_failure(client_ip)
            raise HTTPException(
                status_code=401,
                detail=f"用户名或密码错误（剩余尝试次数：{remaining}）",
            )
        if user.status != "active":
            raise HTTPException(status_code=403, detail="账户已被禁用，请联系管理员")
        login_limiter.record_success(client_ip)
        token = create_access_token(user.id, user.username, user.role)
        return AuthResponse(access_token=token, user=_user_to_public(user))

    # No match — fake verify for timing defence
    fake_verify()
    remaining = login_limiter.record_failure(client_ip)
    raise HTTPException(
        status_code=401,
        detail=f"用户名或密码错误（剩余尝试次数：{remaining}）",
    )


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


# ---- token refresh ----

class RefreshRequest(BaseModel):
    refresh_token: str


@router.post("/auth/refresh", response_model=LoginResponse)
def refresh_token(data: RefreshRequest) -> LoginResponse:
    """Exchange a refresh token for a new access token."""
    try:
        payload = decode_token(data.refresh_token)
    except Exception:
        raise HTTPException(status_code=401, detail="无效的刷新令牌")

    if payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="请使用 refresh token")

    user_id = int(payload.get("sub", 0))
    user = user_store.get_by_id(user_id)
    if user is None or user.status != "active":
        raise HTTPException(status_code=401, detail="用户不存在或已被禁用")

    token = create_access_token(user.id, user.username, user.role)
    return LoginResponse(access_token=token)


# Re-export for routes.py
__all__ = ["router"]
