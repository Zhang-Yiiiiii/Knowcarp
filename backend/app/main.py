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

    _check_security_config()
    await asyncio.to_thread(_warm_up_knowledge_index)
    await asyncio.to_thread(_ensure_admin_account)
    _start_crawler_scheduler()
    tasks = [
        t
        for t in (
            _start_leaderboard_background_task(),
            _start_post_review_background_task(),
        )
        if t is not None
    ]
    try:
        yield
    finally:
        _stop_crawler_scheduler()
        for task in tasks:
            task.cancel()
            try:
                await task
            except BaseException:  # noqa: BLE001 — 任何异常都不该让 lifespan 退出失败
                pass


def _start_crawler_scheduler() -> None:
    try:
        from app.services.crawler_service import start_scheduler
        start_scheduler()
    except Exception:
        LOGGER.exception("crawler scheduler failed to start")


def _stop_crawler_scheduler() -> None:
    try:
        from app.services.crawler_service import stop_scheduler
        stop_scheduler()
    except Exception:
        pass


_KNOWN_WEAK_JWT_SECRETS = {
    "knowcarp-dev-secret",
    "knowcarp-jwt-secret-2026",
    "",
}


def _check_security_config() -> None:
    """Warn loudly when the JWT secret is a known/default value.

    A publicly-known signing key lets anyone forge an admin token. We log this
    as a prominent warning on every startup rather than failing closed, so that
    a misconfigured prod still boots — operators must read the log.
    """
    secret = settings.jwt_secret
    if secret in _KNOWN_WEAK_JWT_SECRETS or len(secret) < 16:
        message = (
            "JWT_SECRET is unset, a known default, or too short. "
            "Anyone who knows it can forge admin tokens. "
            "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
        )
        if settings.app_env != "development":
            LOGGER.warning("INSECURE JWT_SECRET (%s): %s", settings.app_env, message)
        else:
            LOGGER.warning("INSECURE JWT_SECRET (development only): %s", message)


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


def _start_post_review_background_task() -> asyncio.Task | None:
    """构造帖子 LLM 审核服务并启动定时 asyncio task。

    没配 LLM 凭据时拼装会失败，仅 log——手动触发 ``/admin/post-review/run`` 仍可用。
    """

    try:
        from app.api.dependencies import get_post_review_service
        from app.services.post_review import post_review_loop

        service = get_post_review_service()

        async def _run_once() -> None:
            # to_thread：把同步的 LLM/SQLite 调用放线程池，不阻塞 event loop
            await asyncio.to_thread(service.run)

        return asyncio.create_task(post_review_loop(run_once=_run_once))
    except Exception:  # noqa: BLE001
        LOGGER.exception(
            "post-review background task failed to start; manual trigger still available"
        )
        return None


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""

    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.cors_origin_regex_str or None,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)
    return app


app = create_app()
