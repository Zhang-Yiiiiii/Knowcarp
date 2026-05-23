"""排行榜 endpoint：读取背景任务预计算的快照。

请求线程**不跑 LLM**：所有重活在 lifespan 后台任务里跑完写表，本 endpoint
是 O(1) 查表。快照不存在（启动初期 / 后台任务挂了）时返回空 items，
前端能优雅处理。
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_snapshot_store
from app.models.schemas import LeaderboardItemModel, LeaderboardResponse
from app.persistence.snapshot_store import SnapshotStore

router = APIRouter()


@router.get("/reco/leaderboard", response_model=LeaderboardResponse)
def get_leaderboard(
    window: Literal["daily", "weekly", "monthly"] = Query(default="daily"),
    limit: int = Query(default=10, ge=1, le=50),
    snapshot_store: SnapshotStore = Depends(get_snapshot_store),
) -> LeaderboardResponse:
    """读取指定 window 的最新快照，按 limit 截断返回。"""

    snapshot = snapshot_store.load(window)
    if snapshot is None:
        return LeaderboardResponse(
            window=window, data_source="real", computed_at=None, items=[]
        )

    items = list(snapshot.items)[:limit]
    # 老 schema 只允许 "real" / "synthetic"；空快照标 "real"
    raw_source = snapshot.data_source
    data_source: Literal["real", "synthetic"]
    if raw_source == "synthetic":
        data_source = "synthetic"
    else:
        data_source = "real"

    return LeaderboardResponse(
        window=window,
        data_source=data_source,
        computed_at=snapshot.computed_at,
        items=[
            LeaderboardItemModel(
                rank=item.rank,
                representative=item.representative,
                count=item.count,
                sample_question=item.sample_question,
            )
            for item in items
        ],
    )
