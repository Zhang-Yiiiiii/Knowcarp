"""排行榜的背景计算循环。

由 FastAPI lifespan 启动一个 asyncio task：进程内**每 2 小时**对 daily /
weekly / monthly 三个窗口各跑一次 LLM pipeline，结果写入 snapshot 表。
endpoint 只读快照，跑 LLM 的代价不会落到用户请求线程上。

降级（1-7）：如果 LLM 全链路失败，pipeline 会抛异常被本模块捕获并 log，
不影响 lifespan 进程；下一轮再试。endpoint 始终能拿到上一次成功的快照
（或空快照）。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from app.reco.leaderboard import Window

LOGGER = logging.getLogger(__name__)

# 每 2 小时跑一次。低活跃量的校园项目足够，省 LLM 调用
DEFAULT_INTERVAL_SECONDS = 2 * 60 * 60


async def background_pipeline_loop(
    *,
    run_once: Callable[[Window], Awaitable[None]],
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS,
    windows: tuple[Window, ...] = ("daily", "weekly", "monthly"),
) -> None:
    """无限循环：依次跑三个 window 的 pipeline，sleep 后重复。

    设计为接受 ``run_once`` 回调（已绑定 pipeline 实例），方便测试注入
    Fake。生产由 :func:`start_background_task` 拼装。

    异常处理：任何一个 window 跑挂，都仅 log，不让循环退出。
    """

    while True:
        for window in windows:
            try:
                await run_once(window)
            except Exception:  # noqa: BLE001 — 全 catch 防循环退出
                LOGGER.exception("leaderboard pipeline failed for window=%s", window)
        await asyncio.sleep(interval_seconds)


def make_runner(pipeline, limit: int = 10) -> Callable[[Window], Awaitable[None]]:
    """把同步的 :meth:`LeaderboardPipeline.compute` 包成异步可等的 runner。"""

    async def _run(window: Window) -> None:
        # to_thread：把同步的 LLM call 放线程池，不阻塞 event loop
        await asyncio.to_thread(pipeline.compute, window=window, limit=limit)

    return _run
