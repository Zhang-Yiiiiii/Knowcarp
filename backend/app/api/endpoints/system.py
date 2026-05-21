"""System and health endpoints."""

from fastapi import APIRouter

from app.config import settings

router = APIRouter()


@router.get("/health")
def healthcheck() -> dict[str, str]:
    """Return a lightweight service health response."""

    return {"status": "ok", "environment": settings.app_env}
