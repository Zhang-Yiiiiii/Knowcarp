"""排行榜 endpoint 集成测试（新版：读快照）。

用 ``app.dependency_overrides`` 注入 Fake SnapshotStore，验证 endpoint
的契约与参数透传，不触碰 SQLite 也不加载 LLM。
"""

from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from fastapi.testclient import TestClient

from app.api.dependencies import get_snapshot_store
from app.main import app
from app.persistence.snapshot_store import SavedSnapshot
from app.reco.leaderboard import LeaderboardEntry


class _FakeSnapshotStore:
    """记录调用参数并返回预设快照的 Fake。"""

    def __init__(self, snapshots: dict[str, SavedSnapshot | None]):
        self._snapshots = snapshots
        self.calls: list[str] = []

    def load(self, window: str):
        self.calls.append(window)
        return self._snapshots.get(window)


FIXED_NOW = datetime(2026, 5, 23, 12, 0, 0, tzinfo=timezone.utc)


def _make_snapshot(window: str, *items: LeaderboardEntry, data_source: str = "real") -> SavedSnapshot:
    return SavedSnapshot(
        window=window,
        computed_at=FIXED_NOW,
        prompt_version="v1",
        source_message_count=len(items),
        data_source=data_source,
        items=tuple(items),
    )


def _install(store: _FakeSnapshotStore) -> TestClient:
    app.dependency_overrides[get_snapshot_store] = lambda: store
    return TestClient(app)


@pytest.fixture(autouse=True)
def _cleanup_overrides():
    yield
    app.dependency_overrides.pop(get_snapshot_store, None)


# ---------- 契约 ----------


def test_returns_200_with_canonical_shape():
    """返回 200，body 含 window/data_source/items 三字段。"""

    store = _FakeSnapshotStore(
        {
            "daily": _make_snapshot(
                "daily",
                LeaderboardEntry(rank=1, representative="图书馆关门时间", count=7, sample_question="图书馆关门时间"),
                LeaderboardEntry(rank=2, representative="食堂几点关", count=4, sample_question="食堂几点关"),
            )
        }
    )
    response = _install(store).get("/reco/leaderboard?window=daily&limit=10")
    assert response.status_code == 200
    body = response.json()
    assert body["window"] == "daily"
    assert body["data_source"] == "real"
    assert len(body["items"]) == 2
    first = body["items"][0]
    assert set(first.keys()) == {"rank", "representative", "count", "sample_question"}


def test_no_snapshot_returns_empty_items_not_error():
    """快照不存在（启动初期 / 后台挂了）时返回 200 + 空 items。"""

    store = _FakeSnapshotStore({})
    response = _install(store).get("/reco/leaderboard?window=daily")
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["data_source"] == "real"


def test_limit_truncates_snapshot_items():
    """endpoint 按 limit 截断快照里的 items（快照可能存了更多）。"""

    store = _FakeSnapshotStore(
        {
            "daily": _make_snapshot(
                "daily",
                *[
                    LeaderboardEntry(rank=i, representative=f"t{i}", count=10 - i, sample_question=f"t{i}")
                    for i in range(1, 11)
                ],
            )
        }
    )
    response = _install(store).get("/reco/leaderboard?window=daily&limit=3")
    assert len(response.json()["items"]) == 3


def test_window_passed_to_store():
    """请求 window 应原样传给 store.load。"""

    store = _FakeSnapshotStore({"weekly": _make_snapshot("weekly")})
    _install(store).get("/reco/leaderboard?window=weekly")
    assert store.calls == ["weekly"]


# ---------- 参数校验 ----------


def test_invalid_window_returns_422():
    store = _FakeSnapshotStore({})
    response = _install(store).get("/reco/leaderboard?window=yearly")
    assert response.status_code == 422


def test_limit_out_of_range_returns_422():
    store = _FakeSnapshotStore({})
    client = _install(store)
    assert client.get("/reco/leaderboard?limit=0").status_code == 422
    assert client.get("/reco/leaderboard?limit=100").status_code == 422
