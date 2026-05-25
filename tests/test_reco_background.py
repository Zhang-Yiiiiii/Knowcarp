"""背景计算循环单测。

不依赖 pytest-asyncio：用 asyncio.run 手动驱动协程。
"""

import asyncio
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.background import background_pipeline_loop, make_runner


def test_loop_runs_all_windows_and_swallows_errors():
    """循环应依次跑三个 window；某个 window 抛错不影响其余，循环不退出。"""

    async def driver():
        done = asyncio.Event()
        calls: list[str] = []

        async def run_once(window):
            calls.append(window)
            if window == "weekly":
                raise RuntimeError("boom")  # 应被吞掉
            if window == "monthly":
                done.set()

        task = asyncio.create_task(
            background_pipeline_loop(
                run_once=run_once,
                interval_seconds=0.01,
                windows=("daily", "weekly", "monthly"),
            )
        )
        await asyncio.wait_for(done.wait(), timeout=2.0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return calls

    calls = asyncio.run(driver())
    assert set(calls) >= {"daily", "weekly", "monthly"}


def test_loop_continues_after_window_error():
    """weekly 抛错后 monthly 仍应被执行（错误隔离）。"""

    async def driver():
        done = asyncio.Event()
        calls: list[str] = []

        async def run_once(window):
            calls.append(window)
            if window == "weekly":
                raise ValueError("x")
            if window == "monthly":
                done.set()

        task = asyncio.create_task(
            background_pipeline_loop(
                run_once=run_once,
                interval_seconds=0.01,
                windows=("daily", "weekly", "monthly"),
            )
        )
        await asyncio.wait_for(done.wait(), timeout=2.0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return calls

    calls = asyncio.run(driver())
    # weekly 在 monthly 之前，且 monthly 被执行了
    assert calls.index("weekly") < calls.index("monthly")


def test_make_runner_invokes_compute_with_window_and_limit():
    """make_runner 返回的协程应调用 pipeline.compute(window=, limit=)。"""

    class _Pipeline:
        def __init__(self):
            self.calls = []

        def compute(self, *, window, limit):
            self.calls.append((window, limit))

    pipeline = _Pipeline()
    runner = make_runner(pipeline, limit=7)
    asyncio.run(runner("daily"))
    assert pipeline.calls == [("daily", 7)]
