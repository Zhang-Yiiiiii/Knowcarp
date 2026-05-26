"""JWT token creation and verification — dynamic user identity.

Ref: minsh30/Auth-RBAC-API (app/auth/jwt.py)
"""

from datetime import datetime, timedelta, timezone

import jwt

from app.config import settings


def create_access_token(user_id: int, username: str, role: str) -> str:
    """Issue a short-lived access token with dynamic user identity.

    Args:
        user_id: primary key from the users table.
        username: login name.
        role: 'user' or 'admin'.
    """
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_refresh_token(user_id: int) -> str:
    """Issue a long-lived refresh token (7 days)."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "type": "refresh",
        "iat": now,
        "exp": now + timedelta(days=7),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    """Decode and validate a JWT. Raises on invalid/expired tokens."""
    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["exp", "sub", "type"]},
    )
