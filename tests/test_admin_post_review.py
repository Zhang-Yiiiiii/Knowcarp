"""管理员审核入库 API 测试：post-review run / logs + approve 触发入库。

用 dependency_overrides 注入 tmp-db store、fake ingestor、用 FakeLLMClient 的审核服务，
并绕过 JWT（覆盖 get_current_admin）。
"""

from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.api.dependencies import (
    get_current_admin,
    get_knowledge_ingestor,
    get_knowledge_store,
    get_post_review_service,
    get_post_review_store,
    get_post_store,
)
from app.config import settings as global_settings
from app.llm.llm_client import FakeLLMClient
from app.main import app
from app.persistence.knowledge_store import KnowledgeEntryStore
from app.persistence.post_review_store import PostReviewStore
from app.persistence.post_store import PostCommentRecord, PostRecord
from app.services.post_review import PostReviewService, PostReviewVerdict


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    app.dependency_overrides.clear()


class _FakeIngestor:
    def __init__(self) -> None:
        self.ingested: list[str] = []

    def ingest_entry(self, entry) -> bool:
        self.ingested.append(entry.id)
        return True


class _FakeAdminPostStore:
    """admin 测试只关心 mark_comments_featured 调用；其他方法保留 stub。"""

    def __init__(self) -> None:
        self.featured_calls: list[tuple[list[str], bool]] = []

    def mark_comments_featured(self, comment_ids, *, featured=True):
        self.featured_calls.append((list(comment_ids), featured))
        return len(comment_ids)


class _FakePostStore:
    def __init__(self, posts, comments_by_post=None) -> None:
        self._posts = posts
        self._comments = comments_by_post or {}

    def list_posts(self, *, user_id=None, limit=10):
        return self._posts

    def list_comments(self, post_id, *, user_id=None, sort="default"):
        return self._comments.get(post_id, [])


def _post(post_id: str, *, title="标题", content="正文", comment_count=2) -> PostRecord:
    return PostRecord(
        post_id=post_id, board="general", title=title, content=content,
        author_name="某同学", author_user_id="u1", created_at="2026-01-01T00:00:00+00:00",
        like_count=0, comment_count=comment_count, liked_by_me=False,
    )


def _comment(content: str, likes: int = 0) -> PostCommentRecord:
    return PostCommentRecord(
        comment_id=f"c-{content}", post_id="p1", parent_comment_id=None,
        author_name="回复者", content=content, created_at="2026-01-02T00:00:00+00:00",
        like_count=likes, liked_by_me=False, reply_count=0, replies=[],
    )


def _setup(tmp_path, *, llm=None, post_store=None):
    config = global_settings.model_copy(
        update={"app_sqlite_path": tmp_path / "app.sqlite3"}
    )
    entry_store = KnowledgeEntryStore(config=config)
    review_store = PostReviewStore(config=config)
    ingestor = _FakeIngestor()
    fake_post_store = _FakeAdminPostStore()

    app.dependency_overrides[get_current_admin] = lambda: {"sub": "admin", "role": "admin"}
    app.dependency_overrides[get_knowledge_store] = lambda: entry_store
    app.dependency_overrides[get_post_review_store] = lambda: review_store
    app.dependency_overrides[get_knowledge_ingestor] = lambda: ingestor
    app.dependency_overrides[get_post_store] = lambda: fake_post_store
    if llm is not None and post_store is not None:
        service = PostReviewService(
            llm_client=llm, post_store=post_store,
            review_store=review_store, entry_store=entry_store,
        )
        app.dependency_overrides[get_post_review_service] = lambda: service

    return TestClient(app), entry_store, review_store, ingestor, fake_post_store


def test_run_post_review_creates_pending_and_returns_summary(tmp_path) -> None:
    posts = _FakePostStore([_post("p1", title="体测时间")], {"p1": [_comment("第 12 周", 3)]})
    llm = FakeLLMClient(
        default=PostReviewVerdict(valuable=True, reason="有确切答案", question="体测时间？", answer="第 12 周", board="service")
    )
    client, entry_store, _, _, _ = _setup(tmp_path, llm=llm, post_store=posts)

    resp = client.post("/admin/post-review/run")

    assert resp.status_code == 200
    body = resp.json()
    assert body == {"scanned": 1, "reviewed": 1, "valuable": 1}
    listed = entry_store.list(source="post_review")
    assert listed.total == 1
    assert listed.items[0].status == "pending"


def test_post_review_logs_lists_records(tmp_path) -> None:
    posts = _FakePostStore([_post("p1")], {"p1": [_comment("同问")]})
    llm = FakeLLMClient(default=PostReviewVerdict(valuable=False, reason="没有答案"))
    client, _, _, _, _ = _setup(tmp_path, llm=llm, post_store=posts)
    client.post("/admin/post-review/run")

    resp = client.get("/admin/post-review/logs")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["post_id"] == "p1"
    assert item["verdict"] == "not_valuable"
    assert item["reason"] == "没有答案"
    assert item["ingested"] is False


def test_approve_triggers_ingest(tmp_path) -> None:
    client, entry_store, _, ingestor, _ = _setup(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="pending"
    )

    resp = client.post(f"/admin/entries/{entry.id}/approve")

    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"
    assert ingestor.ingested == ["e1"]


def test_create_admin_entry_triggers_ingest(tmp_path) -> None:
    client, entry_store, _, ingestor, _ = _setup(tmp_path)

    resp = client.post(
        "/admin/entries",
        json={"question": "图书馆几点关门", "answer": "22:00", "source": "admin"},
    )

    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"
    assert len(ingestor.ingested) == 1


def test_post_review_logs_join_entry_status(tmp_path) -> None:
    """list_logs 把对应 entry.status join 出来 + 三个 comment id list 返回。"""

    client, entry_store, review_store, _, _ = _setup(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="pending"
    )
    review_store.record(
        post_id="p1", comment_count=2, verdict="valuable", reason="r",
        draft_title="t", draft_content="c", draft_board="general",
        knowledge_entry_id=entry.id,
        reviewed_comment_ids=["c-1", "c-2"],
        supporting_comment_ids=["c-2"],
        ignored_comment_ids=["c-1"],
    )

    resp = client.get("/admin/post-review/logs")
    item = resp.json()["items"][0]
    assert item["entry_status"] == "pending"
    assert item["reviewed_comment_ids"] == ["c-1", "c-2"]
    assert item["supporting_comment_ids"] == ["c-2"]
    assert item["ignored_comment_ids"] == ["c-1"]


def test_post_review_logs_reflects_entry_status_after_reject(tmp_path) -> None:
    """reject 一条 entry 后再拉 logs，对应记录的 entry_status 应是 rejected。"""

    client, entry_store, review_store, _, _ = _setup(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="pending"
    )
    review_store.record(
        post_id="p1", comment_count=1, verdict="valuable", reason="r",
        knowledge_entry_id=entry.id,
    )
    # 经 admin API reject 该 entry
    client.post(f"/admin/entries/{entry.id}/reject", json={"reason": "不准确"})

    item = client.get("/admin/post-review/logs").json()["items"][0]
    assert item["entry_status"] == "rejected"


def test_post_review_logs_entry_status_none_when_no_entry(tmp_path) -> None:
    """not_valuable 记录（没对应 entry）的 entry_status 是 None。"""

    client, _, review_store, _, _ = _setup(tmp_path)
    review_store.record(post_id="p1", comment_count=1, verdict="not_valuable", reason="r")

    item = client.get("/admin/post-review/logs").json()["items"][0]
    assert item["entry_status"] is None


def test_approve_with_featured_comment_ids_marks_post_comments(tmp_path) -> None:
    """approve 时传 featured_comment_ids → post_store.mark_comments_featured 被调。"""

    client, entry_store, _, _, fake_post_store = _setup(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="pending"
    )

    resp = client.post(
        f"/admin/entries/{entry.id}/approve",
        json={"featured_comment_ids": ["c-1", "c-2"]},
    )

    assert resp.status_code == 200
    assert fake_post_store.featured_calls == [(["c-1", "c-2"], True)]


def test_approve_without_featured_ids_skips_mark(tmp_path) -> None:
    """approve 不传 featured_comment_ids 时不会调 mark_comments_featured（避免无意义 SQL）。"""

    client, entry_store, _, _, fake_post_store = _setup(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="pending"
    )

    client.post(f"/admin/entries/{entry.id}/approve")  # 不带 body

    assert fake_post_store.featured_calls == []


def test_reject_does_not_ingest(tmp_path) -> None:
    client, entry_store, _, ingestor, _ = _setup(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="pending"
    )

    resp = client.post(f"/admin/entries/{entry.id}/reject", json={"reason": "答案不准确"})

    assert resp.status_code == 200
    assert resp.json()["status"] == "rejected"
    assert ingestor.ingested == []
