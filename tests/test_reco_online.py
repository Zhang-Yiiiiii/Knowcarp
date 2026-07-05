"""Tests for online recommendation adapters backed by the real post store."""

from pathlib import Path
import os
import sys

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.api.dependencies import get_post_store, get_reco_pipeline
from app.config import Settings
from app.main import app
from app.persistence.post_store import PostStore
from app.persistence.user_store import UserStore
from app.reco.online import (
    OnlineBehaviorRepository,
    OnlinePopularityRecall,
    OnlineVectorRecall,
    PostStoreRepository,
    build_online_pipeline,
)


def _store(tmp_path: Path) -> PostStore:
    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        config = Settings(
            _env_file=None,
            APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3",
            LOGS_DIR=tmp_path / "logs",
        )
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path
    user_store = UserStore()
    user_store._db_path = str(config.app_sqlite_path)
    user_store._ensure_schema()
    try:
        user_store.create(username="test_user", password="test", display_name="测试用户")
    except ValueError:
        pass
    try:
        user_store.create(username="test_user_2", password="test", display_name="我生活你主演")
    except ValueError:
        pass
    return PostStore(config)


def teardown_function() -> None:
    app.dependency_overrides.pop(get_post_store, None)
    app.dependency_overrides.pop(get_reco_pipeline, None)


def test_recommendations_use_online_pipeline_and_keep_post_fields(monkeypatch, tmp_path) -> None:
    """推荐接口走真实帖子 pipeline，同时保留前端需要的帖子字段。"""

    monkeypatch.delenv("RECO_BGE_MODEL_PATH", raising=False)
    import app.api.dependencies as deps

    monkeypatch.setattr(deps, "_online_pipeline", None)
    store = _store(tmp_path)
    app.dependency_overrides[get_post_store] = lambda: store

    response = TestClient(app).get("/reco/recommendations?user_id=user-1&limit=3")

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 2
    assert [item["reason"] for item in items] != [
        "来自帖子库的校园信息流",
        "来自帖子库的校园信息流",
    ]
    assert items[0]["post_id"].startswith("post-")
    assert items[0]["content"]
    assert items[0]["author_name"]
    assert isinstance(items[0]["like_count"], int)
    assert isinstance(items[0]["comment_count"], int)
    assert items[0]["liked_by_me"] is False


def test_online_pipeline_disables_vector_recall_when_bge_load_fails(
    monkeypatch, tmp_path
) -> None:
    """bge 不可用时禁用向量召回，接口仍返回热度/新鲜度推荐。"""

    monkeypatch.setenv("RECO_BGE_MODEL_PATH", "/missing-bge")
    import app.api.dependencies as deps
    import app.reco.online as online

    monkeypatch.setattr(deps, "_online_pipeline", None)

    class _FailingEncoder:
        def __init__(self, model_path: str | None = None) -> None:
            del model_path

        @property
        def dimension(self) -> int:
            raise RuntimeError("cannot load bge")

    monkeypatch.setattr(online, "BgeTextEncoder", _FailingEncoder)
    store = _store(tmp_path)
    app.dependency_overrides[get_post_store] = lambda: store

    response = TestClient(app).get("/reco/recommendations?user_id=user-1&limit=2")

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 2
    assert {item["reason"] for item in items} <= {"近期热门", "最新发布"}


def test_online_vector_recall_uses_user_query_log(monkeypatch, tmp_path) -> None:
    """有用户搜索日志时，在线向量召回按用户兴趣返回语义相关帖子。"""

    store = _store(tmp_path)
    store.list_posts(limit=10)
    query_log = tmp_path / "query_log.jsonl"
    query_log.write_text(
        '{"question":"校园恋爱 散步故事","user_id":"user-1","mode":"retrieval-only"}\n',
        encoding="utf-8",
    )

    class _KeywordEncoder:
        @property
        def dimension(self) -> int:
            return 2

        def encode(self, texts):
            rows = []
            for text in texts:
                if (
                    "在华工，风也替我们慢下来" in text
                    or "校园恋爱 散步故事" in text
                ):
                    rows.append([1.0, 0.0])
                else:
                    rows.append([0.0, 1.0])
            return rows

    recall = OnlineVectorRecall(
        post_repo=PostStoreRepository(store),
        encoder=_KeywordEncoder(),
        query_log_path=query_log,
    )

    assert recall.recall("user-1", 3)[0] == "post-service-print"
    assert recall.recall("anonymous", 1) == []


def test_online_vector_recall_refreshes_user_query_log_without_rebuild(
    monkeypatch, tmp_path
) -> None:
    """同一推荐实例内新增搜索日志后，下一次召回应立即使用新兴趣。"""

    store = _store(tmp_path)
    store.list_posts(limit=10)
    query_log = tmp_path / "query_log.jsonl"

    class _KeywordEncoder:
        @property
        def dimension(self) -> int:
            return 2

        def encode(self, texts):
            rows = []
            for text in texts:
                if (
                    "在华工，风也替我们慢下来" in text
                    or "校园恋爱 散步故事" in text
                ):
                    rows.append([1.0, 0.0])
                else:
                    rows.append([0.0, 1.0])
            return rows

    recall = OnlineVectorRecall(
        post_repo=PostStoreRepository(store),
        encoder=_KeywordEncoder(),
        query_log_path=query_log,
    )

    assert recall.recall("user-1", 3) == []

    query_log.write_text(
        '{"question":"校园恋爱 散步故事","user_id":"user-1","mode":"retrieval-only"}\n',
        encoding="utf-8",
    )

    assert recall.recall("user-1", 3)[0] == "post-service-print"


def test_online_vector_recall_keeps_user_query_logs_isolated(
    monkeypatch, tmp_path
) -> None:
    """新增搜索日志只影响对应用户，不污染其他用户推荐。"""

    store = _store(tmp_path)
    store.list_posts(limit=10)
    query_log = tmp_path / "query_log.jsonl"

    class _KeywordEncoder:
        @property
        def dimension(self) -> int:
            return 2

        def encode(self, texts):
            rows = []
            for text in texts:
                if (
                    "在华工，风也替我们慢下来" in text
                    or "校园恋爱 散步故事" in text
                ):
                    rows.append([1.0, 0.0])
                else:
                    rows.append([0.0, 1.0])
            return rows

    query_log.write_text(
        '{"question":"校园恋爱 散步故事","user_id":"user-1","mode":"retrieval-only"}\n',
        encoding="utf-8",
    )
    recall = OnlineVectorRecall(
        post_repo=PostStoreRepository(store),
        encoder=_KeywordEncoder(),
        query_log_path=query_log,
    )

    assert recall.recall("user-1", 3)[0] == "post-service-print"
    assert recall.recall("user-2", 3) == []


def test_online_vector_recall_uses_recent_twenty_user_queries(
    monkeypatch, tmp_path
) -> None:
    """用户兴趣只取最近 20 条搜索，避免旧兴趣长期污染推荐。"""

    store = _store(tmp_path)
    store.list_posts(limit=10)
    query_log = tmp_path / "query_log.jsonl"

    class _KeywordEncoder:
        @property
        def dimension(self) -> int:
            return 2

        def encode(self, texts):
            rows = []
            for text in texts:
                if (
                    "在华工，风也替我们慢下来" in text
                    or "校园恋爱 散步故事" in text
                ):
                    rows.append([1.0, 0.0])
                elif "华工帮室友找对象（女生）" in text or "室友对象 交友" in text:
                    rows.append([0.0, 1.0])
                else:
                    rows.append([0.0, 1.0])
            return rows

    lines = [
        '{"question":"校园恋爱 散步故事","user_id":"user-1","mode":"retrieval-only"}'
    ]
    lines.extend(
        '{"question":"室友对象 交友","user_id":"user-1","mode":"retrieval-only"}'
        for _ in range(20)
    )
    query_log.write_text("\n".join(lines) + "\n", encoding="utf-8")

    recall = OnlineVectorRecall(
        post_repo=PostStoreRepository(store),
        encoder=_KeywordEncoder(),
        query_log_path=query_log,
    )

    assert recall.recall("user-1", 3)[0] != "post-service-print"


def test_online_vector_recall_uses_read_post_text(monkeypatch, tmp_path) -> None:
    """在线向量召回把用户阅读过的帖子正文并入用户兴趣向量。"""

    store = _store(tmp_path)
    store.list_posts(limit=10)
    store.record_post_events(
        "user-1",
        [{"post_id": "post-service-print", "event_type": "read", "scene": "feed"}],
    )
    query_log = tmp_path / "query_log.jsonl"

    class _KeywordEncoder:
        @property
        def dimension(self) -> int:
            return 2

        def encode(self, texts):
            rows = []
            for text in texts:
                if "在华工，风也替我们慢下来" in text:
                    rows.append([1.0, 0.0])
                else:
                    rows.append([0.0, 1.0])
            return rows

    recall = OnlineVectorRecall(
        post_repo=PostStoreRepository(store),
        behavior_repo=OnlineBehaviorRepository(store),
        encoder=_KeywordEncoder(),
        query_log_path=query_log,
    )

    assert recall.recall("user-1", 3)[0] == "post-service-print"


def test_online_behavior_repository_filters_consumed_posts(tmp_path) -> None:
    """read/comment_open/like 视为已消费帖子，impression 不过滤。"""

    store = _store(tmp_path)
    store.list_posts(limit=10)
    store.record_post_events(
        "user-1",
        [
            {
                "post_id": "post-library-seat",
                "event_type": "impression",
                "scene": "feed",
            },
            {
                "post_id": "post-service-print",
                "event_type": "comment_open",
                "scene": "feed",
            },
        ],
    )

    assert OnlineBehaviorRepository(store).read_post_ids("user-1") == {
        "post-service-print",
    }


def test_online_popularity_recall_keeps_post_store_feed_order(tmp_path) -> None:
    """在线热度召回沿用帖子库的发布时间 / 点赞数排序。"""

    store = _store(tmp_path)
    store.list_posts(limit=10)
    recall = OnlinePopularityRecall(PostStoreRepository(store))

    assert recall.recall("anyone", 3) == [
        "post-library-seat",
        "post-service-print",
    ]


class _FakePostRecord:
    def __init__(self, index: int) -> None:
        self.post_id = f"same-board-{index}"
        self.board = "general"
        self.title = f"同板块帖子 {index}"
        self.content = "正文"
        self.created_at = f"2026-01-{index + 1:02d}T00:00:00+00:00"


class _FakePostStore:
    def __init__(self, count: int) -> None:
        self._records = [_FakePostRecord(i) for i in range(count)]

    def list_posts(self, *, user_id=None, limit=10):
        del user_id
        return self._records[:limit]

    def get_post(self, post_id: str):
        return next((record for record in self._records if record.post_id == post_id), None)

    def consumed_post_ids(self, user_id: str) -> set[str]:
        del user_id
        return set()

    def event_user_ids(self) -> set[str]:
        return set()


def test_online_pipeline_allows_ten_posts_per_board() -> None:
    """在线推荐每个板块最多保留 10 条，而不是旧的 3 条。"""

    pipeline = build_online_pipeline(_FakePostStore(11))

    items = pipeline.recommend("user-1", top_k=20, filter_consumed=False)

    assert len(items) == 10
