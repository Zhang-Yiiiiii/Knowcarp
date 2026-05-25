"""Tests for the recommendation API endpoint.

用 dependency_overrides 注入基于合成数据的流水线，验证端点契约，
**不依赖帖子库、不加载 bge**（设计稿 §7.2）。
"""

from pathlib import Path
import os
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from fastapi.testclient import TestClient

from app.api.dependencies import get_post_store, get_reco_pipeline
from app.main import app
from app.reco.pipeline import RecommendationPipeline
from app.reco.recall import BaseRecall
from app.reco.repository import BehaviorRepository, InMemoryPostRepository
from app.reco.schemas import Post


class _FixedRecall(BaseRecall):
    def __init__(self, ids: list[str]) -> None:
        self._ids = ids

    def recall(self, user_id: str, top_n: int) -> list[str]:
        return list(self._ids)[:top_n]


class _NoReadRepo(BehaviorRepository):
    def read_post_ids(self, user_id: str) -> set[str]:
        return set()


def _synthetic_pipeline() -> RecommendationPipeline:
    posts = [
        Post("p1", "library", "图书馆攻略", "正文", 0),
        Post("p2", "dining", "食堂菜价", "正文", 1),
    ]
    return RecommendationPipeline(
        {"vector": _FixedRecall(["p1", "p2"])},
        InMemoryPostRepository(posts),
        _NoReadRepo(),
    )


def teardown_function() -> None:
    app.dependency_overrides.pop(get_reco_pipeline, None)
    app.dependency_overrides.pop(get_post_store, None)


def _client_with_synthetic() -> TestClient:
    app.dependency_overrides[get_reco_pipeline] = _synthetic_pipeline
    return TestClient(app)


def test_recommendations_returns_pipeline_items_contract() -> None:
    """返回 200 + items 列表，字段符合契约。"""

    response = TestClient(app).get("/reco/recommendations?user_id=u1&limit=5")
    assert response.status_code == 200
    body = response.json()
    assert "items" in body
    assert len(body["items"]) >= 1
    item = body["items"][0]
    assert set(item) >= {
        "post_id",
        "title",
        "board",
        "reco_score",
        "reason",
        "content",
        "author_name",
        "like_count",
        "comment_count",
        "liked_by_me",
        "created_at",
    }
    assert item["post_id"].startswith("post-")
    assert item["content"]


def test_recommendations_anonymous_user_ok() -> None:
    """匿名用户（无 user_id）也返回 200（冷启动兜底）。"""

    assert _client_with_synthetic().get("/reco/recommendations").status_code == 200


def test_recommendations_limit_validation() -> None:
    """limit 超出 [1, 50] 返回 422。"""

    client = _client_with_synthetic()
    assert client.get("/reco/recommendations?limit=0").status_code == 422
    assert client.get("/reco/recommendations?limit=999").status_code == 422


def test_recommendations_sort_validation() -> None:
    """sort 只接受推荐流、热门流和最新流三种排序。"""

    client = _client_with_synthetic()

    assert client.get("/reco/recommendations?sort=unknown").status_code == 422


def test_recommendations_hot_sort_orders_by_weighted_interactions(tmp_path) -> None:
    """hot 排序按点赞、阅读全文和评论的加权热度返回帖子。"""

    from app.config import Settings
    from app.persistence.post_store import PostStore

    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        store = PostStore(
            Settings(_env_file=None, APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3")
        )
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path
    app.dependency_overrides[get_post_store] = lambda: store
    app.dependency_overrides[get_reco_pipeline] = _synthetic_pipeline
    client = TestClient(app)

    client.get("/reco/recommendations?user_id=u1&limit=10&sort=latest")
    for user_index in range(20):
        client.post(
            "/posts/events?user_id=reader-{index}".format(index=user_index),
            json={
                "events": [
                    {
                        "post_id": "post-library-seat",
                        "event_type": "read",
                        "scene": "feed",
                    }
                ]
            },
        )

    response = client.get("/reco/recommendations?user_id=u1&limit=2&sort=hot")

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["post_id"] for item in items] == [
        "post-service-print",
        "post-library-seat",
    ]
    assert [item["reason"] for item in items] == ["热门互动", "热门互动"]
    assert items[0]["reco_score"] == 906
    assert items[1]["reco_score"] == 391


def test_recommendations_disable_consumed_filter_does_not_change_hot_sort(
    monkeypatch, tmp_path
) -> None:
    """hot 流不走推荐过滤开关，仍按全局热度返回。"""

    import app.api.dependencies as deps
    from app.config import Settings
    from app.persistence.post_store import PostStore

    monkeypatch.delenv("RECO_BGE_MODEL_PATH", raising=False)
    monkeypatch.setattr(deps, "_online_pipeline", None)
    monkeypatch.setattr(deps, "_online_pipeline_store_id", None)

    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        store = PostStore(
            Settings(_env_file=None, APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3")
        )
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path
    app.dependency_overrides[get_post_store] = lambda: store

    client = TestClient(app)
    client.post(
        "/posts/events?user_id=user-1",
        json={
            "events": [
                {
                    "post_id": "post-service-print",
                    "event_type": "read",
                    "scene": "feed",
                }
            ]
        },
    )

    response = client.get(
        "/reco/recommendations?"
        "user_id=user-1&limit=3&sort=hot&disable_consumed_filter=true"
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["post_id"] for item in items] == [
        "post-service-print",
        "post-library-seat",
    ]
    assert {item["reason"] for item in items} == {"热门互动"}


def test_recommendations_latest_sort_returns_newest_posts(tmp_path) -> None:
    """latest 排序按帖子发布时间倒序返回真实帖子库数据。"""

    from app.config import Settings
    from app.persistence.post_store import PostStore

    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        store = PostStore(
            Settings(_env_file=None, APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3")
        )
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path
    app.dependency_overrides[get_post_store] = lambda: store
    app.dependency_overrides[get_reco_pipeline] = _synthetic_pipeline

    response = TestClient(app).get(
        "/reco/recommendations?user_id=u1&limit=3&sort=latest"
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["post_id"] for item in items] == [
        "post-library-seat",
        "post-service-print",
    ]
    assert [item["created_at"] for item in items] == sorted(
        [item["created_at"] for item in items], reverse=True
    )
    assert {item["reason"] for item in items} == {"最新发布"}


def test_recommendations_empty_post_store_seeds_campus_posts(monkeypatch, tmp_path) -> None:
    """首次本地库无帖子时，推荐信息流注入校园示例帖子。"""

    monkeypatch.delenv("RECO_BGE_MODEL_PATH", raising=False)
    app.dependency_overrides.pop(get_reco_pipeline, None)
    from app.config import Settings
    from app.persistence.post_store import PostStore

    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        store = PostStore(
            Settings(_env_file=None, APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3")
        )
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path
    app.dependency_overrides[get_post_store] = lambda: store

    response = TestClient(app).get("/reco/recommendations?user_id=u1")

    assert response.status_code == 200
    body = response.json()
    assert len(body["items"]) >= 1
    assert body["items"][0]["post_id"].startswith("post-")
    assert body["items"][0]["content"]


def test_recommendations_refresh_after_post_create(monkeypatch, tmp_path) -> None:
    """推荐流水线已缓存后，发布新帖仍应进入下一次推荐结果。"""

    monkeypatch.delenv("RECO_BGE_MODEL_PATH", raising=False)
    import app.api.dependencies as deps
    from app.config import Settings
    from app.persistence.post_store import PostStore

    monkeypatch.setattr(deps, "_online_pipeline", None)
    monkeypatch.setattr(deps, "_online_pipeline_store_id", None)
    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        store = PostStore(
            Settings(_env_file=None, APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3")
        )
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path
    app.dependency_overrides[get_post_store] = lambda: store
    app.dependency_overrides.pop(get_reco_pipeline, None)
    client = TestClient(app)

    first = client.get(
        "/reco/recommendations?user_id=u1&limit=10&disable_consumed_filter=true"
    )
    assert first.status_code == 200
    assert all(item["title"] != "新发布推荐刷新帖" for item in first.json()["items"])

    created = client.post(
        "/posts?user_id=u1",
        json={
            "board": "general",
            "title": "新发布推荐刷新帖",
            "content": "用于验证推荐缓存刷新。",
        },
    )
    assert created.status_code == 201

    refreshed = client.get(
        "/reco/recommendations?user_id=u1&limit=10&disable_consumed_filter=true"
    )

    assert refreshed.status_code == 200
    assert any(item["title"] == "新发布推荐刷新帖" for item in refreshed.json()["items"])


def test_recommendations_refresh_after_post_delete(monkeypatch, tmp_path) -> None:
    """推荐流水线已缓存后，删除帖子应从下一次推荐结果中移除。"""

    monkeypatch.delenv("RECO_BGE_MODEL_PATH", raising=False)
    import app.api.dependencies as deps
    from app.config import Settings
    from app.persistence.post_store import PostStore

    monkeypatch.setattr(deps, "_online_pipeline", None)
    monkeypatch.setattr(deps, "_online_pipeline_store_id", None)
    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        store = PostStore(
            Settings(_env_file=None, APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3")
        )
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path
    app.dependency_overrides[get_post_store] = lambda: store
    app.dependency_overrides.pop(get_reco_pipeline, None)
    client = TestClient(app)

    created = client.post(
        "/posts?user_id=u1",
        json={
            "board": "general",
            "title": "待删除推荐缓存帖",
            "content": "用于验证删除后推荐缓存刷新。",
        },
    )
    assert created.status_code == 201
    post_id = created.json()["post_id"]

    before_delete = client.get(
        "/reco/recommendations?user_id=u1&limit=10&disable_consumed_filter=true"
    )
    assert before_delete.status_code == 200
    assert any(item["post_id"] == post_id for item in before_delete.json()["items"])

    deleted = client.delete(f"/posts/{post_id}?user_id=u1")
    assert deleted.status_code == 204

    refreshed = client.get(
        "/reco/recommendations?user_id=u1&limit=10&disable_consumed_filter=true"
    )
    assert refreshed.status_code == 200
    assert all(item["post_id"] != post_id for item in refreshed.json()["items"])


def test_recommendations_use_online_pipeline_when_bge_path_set(monkeypatch) -> None:
    """设了 RECO_BGE_MODEL_PATH 时仍使用在线流水线，不进入合成演示数据。"""

    import app.api.dependencies as deps

    monkeypatch.setenv("RECO_BGE_MODEL_PATH", "/fake-bge")
    monkeypatch.setattr(deps, "_online_pipeline", None)
    monkeypatch.setattr(deps, "_build_online_pipeline", lambda store: _synthetic_pipeline())
    app.dependency_overrides.pop(get_reco_pipeline, None)

    response = TestClient(app).get("/reco/recommendations?user_id=u1&limit=3")
    assert response.status_code == 200
    assert "items" in response.json()


def test_recommendations_use_new_query_log_without_pipeline_rebuild(
    monkeypatch, tmp_path
) -> None:
    """推荐流水线已缓存后，新增搜索日志下一次请求仍应立即影响排序。"""

    import app.api.dependencies as deps
    import app.reco.online as online
    from app.config import Settings
    from app.persistence.post_store import PostStore

    class _KeywordEncoder:
        def __init__(self, model_path: str | None = None) -> None:
            del model_path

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

    monkeypatch.setenv("RECO_BGE_MODEL_PATH", str(tmp_path / "fake-bge"))
    (tmp_path / "fake-bge").mkdir()
    monkeypatch.setattr(online, "BgeTextEncoder", _KeywordEncoder)
    monkeypatch.setattr(deps, "_online_pipeline", None)
    monkeypatch.setattr(deps, "_online_pipeline_store_id", None)

    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        config = Settings(
            _env_file=None,
            APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3",
            logs_dir=tmp_path / "logs",
        )
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path
    store = PostStore(config)
    monkeypatch.setattr(online.settings, "logs_dir", config.logs_dir)
    app.dependency_overrides[get_post_store] = lambda: store

    client = TestClient(app)
    first = client.get(
        "/reco/recommendations?user_id=user-1&limit=3&sort=recommended"
    )
    assert first.status_code == 200
    assert first.json()["items"][0]["post_id"] == "post-library-seat"

    config.logs_dir.mkdir(parents=True, exist_ok=True)
    (config.logs_dir / "query_log.jsonl").write_text(
        '{"question":"校园恋爱 散步故事","user_id":"user-1","mode":"retrieval-only"}\n',
        encoding="utf-8",
    )

    second = client.get(
        "/reco/recommendations?user_id=user-1&limit=3&sort=recommended"
    )
    assert second.status_code == 200
    assert second.json()["items"][0]["post_id"] == "post-service-print"


def test_recommendations_disable_consumed_filter_returns_consumed_post(
    monkeypatch, tmp_path
) -> None:
    """调试参数开启后，recommended 流允许已消费帖子重新出现。"""

    import app.api.dependencies as deps
    from app.config import Settings
    from app.persistence.post_store import PostStore

    monkeypatch.delenv("RECO_BGE_MODEL_PATH", raising=False)
    monkeypatch.setattr(deps, "_online_pipeline", None)
    monkeypatch.setattr(deps, "_online_pipeline_store_id", None)

    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        store = PostStore(
            Settings(_env_file=None, APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3")
        )
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path
    app.dependency_overrides[get_post_store] = lambda: store

    client = TestClient(app)
    client.post(
        "/posts/events?user_id=user-1",
        json={
            "events": [
                {
                    "post_id": "post-library-seat",
                    "event_type": "read",
                    "scene": "feed",
                }
            ]
        },
    )

    filtered = client.get(
        "/reco/recommendations?user_id=user-1&limit=3&sort=recommended"
    )
    debug = client.get(
        "/reco/recommendations?"
        "user_id=user-1&limit=3&sort=recommended&disable_consumed_filter=true"
    )

    assert filtered.status_code == 200
    assert debug.status_code == 200
    assert "post-library-seat" not in [
        item["post_id"] for item in filtered.json()["items"]
    ]
    assert "post-library-seat" in [item["post_id"] for item in debug.json()["items"]]


def test_recommendations_disable_consumed_filter_does_not_change_latest_sort(
    monkeypatch, tmp_path
) -> None:
    """latest 流不走推荐过滤开关，仍按帖子发布时间返回。"""

    import app.api.dependencies as deps
    from app.config import Settings
    from app.persistence.post_store import PostStore

    monkeypatch.delenv("RECO_BGE_MODEL_PATH", raising=False)
    monkeypatch.setattr(deps, "_online_pipeline", None)
    monkeypatch.setattr(deps, "_online_pipeline_store_id", None)

    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        store = PostStore(
            Settings(_env_file=None, APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3")
        )
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path
    app.dependency_overrides[get_post_store] = lambda: store

    response = TestClient(app).get(
        "/reco/recommendations?"
        "user_id=user-1&limit=3&sort=latest&disable_consumed_filter=true"
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["post_id"] for item in items] == [
        "post-library-seat",
        "post-service-print",
    ]
    assert {item["reason"] for item in items} == {"最新发布"}
