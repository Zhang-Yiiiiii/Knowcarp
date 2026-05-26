"""帖子审核背景循环单测。

不依赖 pytest-asyncio：用 asyncio.run 手动驱动协程（对齐 test_reco_background）。
"""

import asyncio
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.services.post_review import post_review_loop


def test_loop_runs_repeatedly_and_swallows_errors():
    """单轮抛错应被吞掉、循环继续到下一轮。"""

    async def driver():
        done = asyncio.Event()
        calls: list[int] = []

        async def run_once():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("boom")  # 第一轮抛错，应被吞
            done.set()

        task = asyncio.create_task(
            post_review_loop(run_once=run_once, interval_seconds=0.01)
        )
        await asyncio.wait_for(done.wait(), timeout=2.0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return calls

    calls = asyncio.run(driver())
    assert len(calls) >= 2  # 第一轮抛错后循环没退出，跑到了第二轮
