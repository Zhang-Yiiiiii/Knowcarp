"""KnowledgeIngestor 测试：approved 条目入库 + 帖子终态标记 + rebuild 合并。

用 fake index_service（记录 insert / 控制 has_index）+ 真实 tmp-db 的 entry/review store。
"""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import settings as global_settings
from app.persistence.knowledge_store import KnowledgeEntryStore
from app.persistence.post_review_store import PostReviewStore
from app.services.knowledge_ingest import KnowledgeIngestor


def _stores(tmp_path: Path) -> tuple[PostReviewStore, KnowledgeEntryStore]:
    config = global_settings.model_copy(
        update={"app_sqlite_path": tmp_path / "app.sqlite3"}
    )
    return PostReviewStore(config=config), KnowledgeEntryStore(config=config)


class _FakeIndexService:
    def __init__(self, *, has_index: bool = True) -> None:
        self.inserted: list[dict] = []
        self.deleted: list[str] = []
        self._has_index = has_index

    def insert_knowledge_entry(self, *, entry_id, question, answer, keywords=None, source="admin") -> bool:
        if not self._has_index:
            return False
        self.inserted.append({"entry_id": entry_id, "source": source})
        return True

    def delete_knowledge_entry(self, entry_id) -> bool:
        if not self._has_index:
            return False
        self.deleted.append(entry_id)
        return True

    def knowledge_entry_document(self, *, entry_id, question, answer, keywords=None, source="admin") -> dict:
        return {"entry_id": entry_id, "source": source}


def _ingestor(tmp_path, *, has_index=True):
    review_store, entry_store = _stores(tmp_path)
    fake_index = _FakeIndexService(has_index=has_index)
    ingestor = KnowledgeIngestor(
        index_service=fake_index, entry_store=entry_store, review_store=review_store
    )
    return ingestor, fake_index, review_store, entry_store


def test_ingest_post_review_entry_inserts_and_marks_post_ingested(tmp_path) -> None:
    ingestor, fake_index, review_store, entry_store = _ingestor(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="approved"
    )
    review_store.record(
        post_id="p1", comment_count=2, verdict="valuable", reason="r", knowledge_entry_id="e1"
    )

    ok = ingestor.ingest_entry(entry)

    assert ok is True
    assert fake_index.inserted == [{"entry_id": "e1", "source": "post_review"}]
    assert review_store.has_ingested_post("p1") is True


def test_ingest_admin_entry_does_not_touch_reviews(tmp_path) -> None:
    ingestor, fake_index, review_store, entry_store = _ingestor(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="admin", status="approved"
    )
    # 另一个帖子的待审记录，必须不受 admin 条目入库影响
    review_store.record(
        post_id="p2", comment_count=1, verdict="valuable", reason="r", knowledge_entry_id="e2"
    )

    ingestor.ingest_entry(entry)

    assert fake_index.inserted[0]["source"] == "admin"
    assert review_store.has_ingested_post("p2") is False


def test_ingest_returns_false_when_index_not_ready_but_still_marks_post(tmp_path) -> None:
    ingestor, fake_index, review_store, entry_store = _ingestor(tmp_path, has_index=False)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="approved"
    )
    review_store.record(
        post_id="p1", comment_count=2, verdict="valuable", reason="r", knowledge_entry_id="e1"
    )

    ok = ingestor.ingest_entry(entry)

    assert ok is False
    assert fake_index.inserted == []
    assert review_store.has_ingested_post("p1") is True  # 仍进终态（SQLite 是真相源）


def test_forget_post_review_entry_deletes_and_unmarks_ingested(tmp_path) -> None:
    """删 entry 时索引按 doc_id 删 + 把帖子审核状态翻回非终态。"""

    ingestor, fake_index, review_store, entry_store = _ingestor(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="approved",
    )
    review_store.record(
        post_id="p1", comment_count=2, verdict="valuable", reason="r", knowledge_entry_id="e1",
    )
    review_store.mark_ingested("e1")
    assert review_store.has_ingested_post("p1") is True

    ok = ingestor.forget_entry(entry)

    assert ok is True
    assert fake_index.deleted == ["e1"]
    assert review_store.has_ingested_post("p1") is False  # 帖子可被重新捞回审核


def test_forget_admin_entry_only_deletes_from_index(tmp_path) -> None:
    """admin 来源 entry forget 只删索引，不动 post_reviews。"""

    ingestor, fake_index, review_store, entry_store = _ingestor(tmp_path)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="admin", status="approved",
    )
    review_store.record(
        post_id="p2", comment_count=1, verdict="valuable", reason="r", knowledge_entry_id="e2",
    )
    review_store.mark_ingested("e2")

    ingestor.forget_entry(entry)

    assert fake_index.deleted == ["e1"]
    assert review_store.has_ingested_post("p2") is True  # 不受 admin 条目删除影响


def test_forget_returns_false_when_index_not_ready_but_still_unmarks(tmp_path) -> None:
    """索引未就绪时 forget 返回 False、但帖子审核状态仍翻回（SQLite 是真相源）。"""

    ingestor, fake_index, review_store, entry_store = _ingestor(tmp_path, has_index=False)
    entry = entry_store.create(
        entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="approved",
    )
    review_store.record(
        post_id="p1", comment_count=2, verdict="valuable", reason="r", knowledge_entry_id="e1",
    )
    review_store.mark_ingested("e1")

    ok = ingestor.forget_entry(entry)

    assert ok is False
    assert fake_index.deleted == []
    assert review_store.has_ingested_post("p1") is False  # 仍翻回


def test_approved_documents_returns_only_approved(tmp_path) -> None:
    ingestor, _, _, entry_store = _ingestor(tmp_path)
    entry_store.create(entry_id="e1", question="q1", answer="a1", keywords=[], source="admin", status="approved")
    entry_store.create(entry_id="e2", question="q2", answer="a2", keywords=[], source="post_review", status="pending")
    entry_store.create(entry_id="e3", question="q3", answer="a3", keywords=[], source="admin", status="approved")

    docs = ingestor.approved_documents()

    assert {d["entry_id"] for d in docs} == {"e1", "e3"}
