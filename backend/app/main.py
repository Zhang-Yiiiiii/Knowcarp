"""FastAPI application entry point for the KnowCarp service."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from time import perf_counter

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router
from app.config import settings
from app.services.index_service import index_service

LOGGER = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ARG001
    """启动时预热知识库、同步管理员账户并拉起排行榜背景任务。"""

    await asyncio.to_thread(_warm_up_knowledge_index)
    await asyncio.to_thread(_ensure_admin_account)
    task = _start_leaderboard_background_task()
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, BaseException):  # noqa: BLE001
                pass


def _ensure_admin_account() -> None:
    """Sync the configured admin account to the users table on startup."""
    try:
        from app.persistence.user_store import user_store

        user_store.ensure_admin()
    except Exception:
        LOGGER.exception("admin account sync failed; admin login may not work")


def _warm_up_knowledge_index() -> None:
    """Load embedding settings and the persisted index during startup.

    Startup warmup shifts the first-request index load cost to process boot.
    Failures are logged and requests can still fall back to lazy loading later.
    """

    started_at = perf_counter()
    try:
        index_service.load_index()
    except Exception:  # noqa: BLE001
        LOGGER.exception(
            "knowledge index warmup failed; chat requests will load lazily"
        )
        return

    LOGGER.info(
        "knowledge index warmup completed in %.3fs",
        perf_counter() - started_at,
    )


def _start_leaderboard_background_task() -> asyncio.Task | None:
    """构造背景 pipeline 并启动 asyncio task。

    全 catch 一层，任何拼装错误（如 LLM 未配置）都仅 log，不影响主服务。
    """

    try:
        from app.api.dependencies import get_leaderboard_pipeline
        from app.reco.background import background_pipeline_loop, make_runner

        pipeline = get_leaderboard_pipeline()
        runner = make_runner(pipeline)
        return asyncio.create_task(background_pipeline_loop(run_once=runner))
    except Exception:  # noqa: BLE001
        LOGGER.exception(
            "leaderboard background task failed to start; endpoint will return empty"
        )
        return None


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""

    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)
    return app


app = create_app()
