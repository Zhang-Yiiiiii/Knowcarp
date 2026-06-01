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
        self.forgotten: list[str] = []

    def ingest_entry(self, entry) -> bool:
        self.ingested.append(entry.id)
        return True

    def forget_entry(self, entry) -> bool:
        self.forgotten.append(entry.id)
        return True


class _FakeAdminPostStore:
    """admin 测试用：记录 mark_comments_featured；可注入 get_post / list_comments 数据。"""

    def __init__(self, posts=None, comments_by_post=None) -> None:
        self.featured_calls: list[tuple[list[str], bool]] = []
        self._posts = posts or {}
        self._comments = comments_by_post or {}

    def mark_comments_featured(self, comment_ids, *, featured=True):
        self.featured_calls.append((list(comment_ids), featured))
        return len(comment_ids)

    def get_post(self, post_id, *, user_id=None):
        return self._posts.get(post_id)

    def list_comments(self, post_id, *, user_id=None, sort="default"):
        return self._comments.get(post_id, [])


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
        like_count=0, comment_count=comment_count, collect_count=0,
        liked_by_me=False, collected_by_me=False,
    )


def _comment(content: str, likes: int = 0) -> PostCommentRecord:
    return PostCommentRecord(
        comment_id=f"c-{content}", post_id="p1", parent_comment_id=None,
        author_name="回复者", content=content, created_at="2026-01-02T00:00:00+00:00",
        like_count=likes, liked_by_me=False, reply_count=0, replies=[],
    )


def _setup(tmp_path, *, llm=None, post_store=None, admin_post_store=None):
    config = global_settings.model_copy(
        update={"app_sqlite_path": tmp_path / "app.sqlite3"}
    )
    entry_store = KnowledgeEntryStore(config=config)
    review_store = PostReviewStore(config=config)
    ingestor = _FakeIngestor()
    fake_post_store = admin_post_store or _FakeAdminPostStore()

    # PR #21 changed get_current_admin to return UserRow; build a minimal stand-in
    from app.persistence.user_store import UserRow as _UserRow
    _fake_admin = _UserRow(
        id=1, username="admin", password="", display_name="admin",
        email="", avatar="", role="admin", bio="", status="active",
        created_at="", updated_at="",
    )
    app.dependency_overrides[get_current_admin] = lambda: _fake_admin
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


def test_review_candidates_returns_full_context(tmp_path) -> None:
    """审核工作区聚合接口：每条待审候选带原帖 + 采纳/忽略评论原文 + 草稿 + 理由。"""

    admin_store = _FakeAdminPostStore(
        posts={"p1": _post("p1", title="杜卿C++评分", content="评分标准是怎样的？")},
        comments_by_post={
            "p1": [
                _comment("平时做得好期末给高分", 9),
                _comment("蹲一个"),
            ]
        },
    )
    client, entry_store, review_store, _, _ = _setup(tmp_path, admin_post_store=admin_store)
    entry = entry_store.create(
        entry_id="e1", question="杜卿C++评分标准？", answer="评分看平时表现",
        keywords=[], source="post_review", status="pending",
    )
    review_store.record(
        post_id="p1", comment_count=2, verdict="valuable", reason="评论给出具体说法",
        knowledge_entry_id="e1",
        reviewed_comment_ids=["c-平时做得好期末给高分", "c-蹲一个"],
        supporting_comment_ids=["c-平时做得好期末给高分"],
        ignored_comment_ids=["c-蹲一个"],
    )

    resp = client.get("/admin/post-review/candidates")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    cand = body["items"][0]
    assert cand["entry_id"] == "e1"
    assert cand["question"] == "杜卿C++评分标准？"
    assert cand["answer"] == "评分看平时表现"
    assert cand["reason"] == "评论给出具体说法"
    assert cand["post_title"] == "杜卿C++评分"
    assert cand["post_content"] == "评分标准是怎样的？"
    assert cand["post_missing"] is False
    # 采纳/忽略评论显示原文（不是 id）
    assert [c["content"] for c in cand["supporting_comments"]] == ["平时做得好期末给高分"]
    assert cand["supporting_comments"][0]["like_count"] == 9
    assert [c["content"] for c in cand["ignored_comments"]] == ["蹲一个"]


def test_review_candidates_marks_post_missing_when_deleted(tmp_path) -> None:
    """原帖已被删 → post_missing=True，不报错。"""

    admin_store = _FakeAdminPostStore(posts={}, comments_by_post={})
    client, entry_store, review_store, _, _ = _setup(tmp_path, admin_post_store=admin_store)
    entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[],
        source="post_review", status="pending",
    )
    review_store.record(
        post_id="gone", comment_count=1, verdict="valuable", reason="r",
        knowledge_entry_id="e1",
    )

    cand = client.get("/admin/post-review/candidates").json()["items"][0]
    assert cand["post_missing"] is True
    assert cand["supporting_comments"] == []


def test_review_candidates_only_pending_post_review(tmp_path) -> None:
    """只返回 pending + post_review 的候选，approved / admin 来源不在其中。"""

    client, entry_store, _, _, _ = _setup(tmp_path)
    entry_store.create(entry_id="e1", question="q1", answer="a", keywords=[], source="post_review", status="approved")
    entry_store.create(entry_id="e2", question="q2", answer="a", keywords=[], source="admin", status="pending")

    body = client.get("/admin/post-review/candidates").json()
    assert body["total"] == 0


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


def test_update_approved_entry_re_ingests(tmp_path) -> None:
    """改已 approved 条目 → 重新插入索引（doc_id 稳定，覆盖旧 Document）。"""

    client, entry_store, _, ingestor, _ = _setup(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="旧问题", answer="旧答案", keywords=[],
        source="admin", status="approved",
    )

    resp = client.put(
        f"/admin/entries/{entry.id}",
        json={"question": "新问题", "answer": "新答案"},
    )

    assert resp.status_code == 200
    assert resp.json()["question"] == "新问题"
    assert ingestor.ingested == ["e1"]  # 改完触发重新 ingest


def test_update_pending_entry_does_not_ingest(tmp_path) -> None:
    """改的是 pending 条目（还没批准）→ 不该插入索引。"""

    client, entry_store, _, ingestor, _ = _setup(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[],
        source="post_review", status="pending",
    )

    client.put(f"/admin/entries/{entry.id}", json={"question": "q2"})

    assert ingestor.ingested == []


def test_delete_entry_calls_forget(tmp_path) -> None:
    """删 entry 时调 ingestor.forget_entry 联动清索引 + 翻回 post_reviews 终态。"""

    client, entry_store, _, ingestor, _ = _setup(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[],
        source="post_review", status="approved",
    )

    resp = client.delete(f"/admin/entries/{entry.id}")

    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert ingestor.forgotten == ["e1"]
    assert entry_store.get(entry.id) is None  # SQLite 确实删了


def test_delete_missing_entry_404(tmp_path) -> None:
    client, _, _, ingestor, _ = _setup(tmp_path)

    resp = client.delete("/admin/entries/ghost")

    assert resp.status_code == 404
    assert ingestor.forgotten == []


def test_get_post_review_log_by_entry_returns_latest_with_status(tmp_path) -> None:
    """按 entry_id 单查最新审核记录，带 entry_status。"""

    client, entry_store, review_store, _, _ = _setup(tmp_path)
    entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[],
        source="post_review", status="pending",
    )
    review_store.record(
        post_id="p1", comment_count=1, verdict="valuable", reason="old",
        knowledge_entry_id="e1",
    )
    review_store.record(
        post_id="p1", comment_count=3, verdict="valuable", reason="new",
        knowledge_entry_id="e1",
        supporting_comment_ids=["c-3"],
    )

    resp = client.get("/admin/post-review/logs/by-entry/e1")

    assert resp.status_code == 200
    body = resp.json()
    assert body["reason"] == "new"  # 最新一条
    assert body["supporting_comment_ids"] == ["c-3"]
    assert body["entry_status"] == "pending"


def test_get_post_review_log_by_entry_404_when_missing(tmp_path) -> None:
    client, _, _, _, _ = _setup(tmp_path)
    resp = client.get("/admin/post-review/logs/by-entry/ghost")
    assert resp.status_code == 404


def test_post_review_status_initial(tmp_path) -> None:
    """从未跑过时 status 接口返回 running=False, 没有 last_*。"""

    posts = _FakePostStore([], {})
    llm = FakeLLMClient(default=PostReviewVerdict(valuable=False, reason="r"))
    client, _, _, _, _ = _setup(tmp_path, llm=llm, post_store=posts)

    resp = client.get("/admin/post-review/status")

    assert resp.status_code == 200
    body = resp.json()
    assert body["running"] is False
    assert body["last_run_at"] is None
    assert body["last_summary"] is None
    assert body["last_error"] is None
    assert body["interval_seconds"] >= 0
    assert "llm_configured" in body


def test_feature_comments_endpoint_marks_and_unmarks(tmp_path) -> None:
    """POST /admin/comments/feature 标 / 取消标精选评论。"""

    client, _, _, _, fake_post_store = _setup(tmp_path)

    r1 = client.post(
        "/admin/comments/feature",
        json={"comment_ids": ["c-1", "c-2"], "featured": True},
    )
    assert r1.status_code == 200
    assert r1.json() == {"affected": 2}
    assert fake_post_store.featured_calls[-1] == (["c-1", "c-2"], True)

    r2 = client.post(
        "/admin/comments/feature",
        json={"comment_ids": ["c-1"], "featured": False},
    )
    assert r2.status_code == 200
    assert fake_post_store.featured_calls[-1] == (["c-1"], False)


def test_feature_comments_rejects_empty_list(tmp_path) -> None:
    """空 comment_ids 列表 → 422（schema min_length=1）。"""

    client, _, _, _, _ = _setup(tmp_path)
    resp = client.post(
        "/admin/comments/feature",
        json={"comment_ids": [], "featured": True},
    )
    assert resp.status_code == 422


def test_post_review_status_records_last_summary_after_run(tmp_path) -> None:
    """跑完一轮后 status 接口能看到 last_summary 和 last_run_at。"""

    posts = _FakePostStore([_post("p1")], {"p1": [_comment("c")]})
    llm = FakeLLMClient(default=PostReviewVerdict(valuable=False, reason="r"))
    client, _, _, _, _ = _setup(tmp_path, llm=llm, post_store=posts)

    client.post("/admin/post-review/run")

    body = client.get("/admin/post-review/status").json()
    assert body["running"] is False
    assert body["last_run_at"] is not None
    assert body["last_summary"]["scanned"] == 1
    assert body["last_error"] is None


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
