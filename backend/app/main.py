"""FastAPI application entry point for the KnowCarp service."""

from fastapi import FastAPI

from app.api.routes import router as api_router
from app.config import settings


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""

    app = FastAPI(title=settings.app_name)
    app.include_router(api_router)
    return app


app = create_app()
