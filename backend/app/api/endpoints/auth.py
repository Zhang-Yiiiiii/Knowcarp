"""Authentication endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.dependencies import get_current_admin
from app.auth.admin import verify_admin
from app.auth.jwt import create_access_token
from app.models.schemas import LoginRequest, LoginResponse, UserInfoResponse

router = APIRouter()
security = HTTPBearer()


@router.post("/auth/login", response_model=LoginResponse)
def login(request: LoginRequest) -> LoginResponse:
    if not verify_admin(request.username, request.password):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    token = create_access_token(request.username)
    return LoginResponse(access_token=token)


@router.get("/auth/me", response_model=UserInfoResponse)
def me(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> UserInfoResponse:
    """Return info about the current authenticated user."""
    from app.auth.jwt import decode_token

    try:
        payload = decode_token(credentials.credentials)
    except Exception:
        raise HTTPException(status_code=401, detail="无效的认证令牌")
    return UserInfoResponse(username=payload.get("sub", ""), role=payload.get("role", ""))
