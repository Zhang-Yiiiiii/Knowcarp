"""Admin credential verification."""

from app.config import settings


def verify_admin(username: str, password: str) -> bool:
    return username == settings.admin_username and password == settings.admin_password
