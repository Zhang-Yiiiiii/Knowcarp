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


def test_recommendations_demo_mode_when_bge_path_set(monkeypatch) -> None:
    """设了 RECO_BGE_MODEL_PATH 时进入演示模式（合成数据 + bge），不再 503。"""

    import app.api.dependencies as deps

    monkeypatch.setenv("RECO_BGE_MODEL_PATH", "/fake-bge")
    monkeypatch.setattr(deps, "_demo_pipeline", None)
    # 替换真实 bge 构造，避免测试加载模型
    monkeypatch.setattr(deps, "_build_demo_pipeline", lambda path: _synthetic_pipeline())
    app.dependency_overrides.pop(get_reco_pipeline, None)

    response = TestClient(app).get("/reco/recommendations?user_id=u1&limit=3")
    assert response.status_code == 200
    assert "items" in response.json()
