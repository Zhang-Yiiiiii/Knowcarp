"""PostReviewStore 测试：帖子 LLM 审核记录的持久化 + 候选筛选所需的状态查询。

直接跑 SQL 不用 Fake：用 tmp_path 隔离每个测试的 SQLite 文件。
post_reviews 表一表两用——既是候选筛选用的状态（每帖最新审核、是否已入库），
也是后台可见的审核轨迹（每次判定 append 一行，含理由与草稿）。
"""

from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import settings as global_settings
from app.persistence.post_review_store import PostReviewStore


@pytest.fixture
def store(tmp_path: Path) -> PostReviewStore:
    """每个测试用一个独立的临时 SQLite 库。"""

    config = global_settings.model_copy(
        update={"app_sqlite_path": tmp_path / "app.sqlite3"}
    )
    return PostReviewStore(config=config)


def test_record_and_get_latest_round_trip(store: PostReviewStore) -> None:
    record = store.record(
        post_id="post-1",
        comment_count=3,
        verdict="valuable",
        reason="问题清晰、回复给出了确切答案",
        draft_title="体测时间",
        draft_content="今年体测在第 12 周。",
        draft_board="service",
        knowledge_entry_id="entry-1",
    )

    latest = store.get_latest("post-1")
    assert latest is not None
    assert latest.id == record.id
    assert latest.post_id == "post-1"
    assert latest.comment_count == 3
    assert latest.verdict == "valuable"
    assert latest.reason == "问题清晰、回复给出了确切答案"
    assert latest.draft_title == "体测时间"
    assert latest.draft_content == "今年体测在第 12 周。"
    assert latest.draft_board == "service"
    assert latest.knowledge_entry_id == "entry-1"
    assert latest.ingested is False


def test_get_latest_returns_newest(store: PostReviewStore) -> None:
    store.record(post_id="post-1", comment_count=1, verdict="not_valuable", reason="还没人回复")
    store.record(post_id="post-1", comment_count=4, verdict="valuable", reason="有了确切回复")

    latest = store.get_latest("post-1")
    assert latest is not None
    assert latest.comment_count == 4
    assert latest.verdict == "valuable"


def test_get_latest_missing_returns_none(store: PostReviewStore) -> None:
    assert store.get_latest("nope") is None


def test_not_valuable_record_has_no_draft(store: PostReviewStore) -> None:
    store.record(post_id="post-2", comment_count=2, verdict="not_valuable", reason="只是闲聊")
    latest = store.get_latest("post-2")
    assert latest is not None
    assert latest.verdict == "not_valuable"
    assert latest.draft_title is None
    assert latest.knowledge_entry_id is None
    assert latest.ingested is False


def test_list_logs_desc_and_pagination(store: PostReviewStore) -> None:
    for i in range(5):
        store.record(
            post_id=f"post-{i}",
            comment_count=i,
            verdict="valuable" if i % 2 else "not_valuable",
            reason=f"r{i}",
        )

    page1 = store.list_logs(page=1, page_size=2)
    assert page1.total == 5
    assert len(page1.items) == 2
    # 倒序：最新（post-4）在最前
    assert page1.items[0].post_id == "post-4"
    assert page1.items[1].post_id == "post-3"

    page3 = store.list_logs(page=3, page_size=2)
    assert len(page3.items) == 1
    assert page3.items[0].post_id == "post-0"


def test_mark_ingested_flips_has_ingested(store: PostReviewStore) -> None:
    store.record(
        post_id="post-9",
        comment_count=2,
        verdict="valuable",
        reason="可入库",
        draft_title="t",
        draft_content="c",
        draft_board="general",
        knowledge_entry_id="entry-9",
    )
    assert store.has_ingested_post("post-9") is False

    flipped = store.mark_ingested("entry-9")
    assert flipped is True
    assert store.has_ingested_post("post-9") is True
    # 标记后再取最新，ingested 应为 True
    latest = store.get_latest("post-9")
    assert latest is not None and latest.ingested is True


def test_mark_ingested_unknown_entry_returns_false(store: PostReviewStore) -> None:
    assert store.mark_ingested("ghost") is False


def test_record_round_trip_comment_id_classification(store: PostReviewStore) -> None:
    store.record(
        post_id="p1",
        comment_count=4,
        verdict="valuable",
        reason="r",
        reviewed_comment_ids=["c-1", "c-2", "c-3", "c-4"],
        supporting_comment_ids=["c-3"],
        ignored_comment_ids=["c-1", "c-2"],
    )
    latest = store.get_latest("p1")
    assert latest is not None
    assert latest.reviewed_comment_ids == ["c-1", "c-2", "c-3", "c-4"]
    assert latest.supporting_comment_ids == ["c-3"]
    assert latest.ignored_comment_ids == ["c-1", "c-2"]


def test_list_by_post_returns_chronological(store: PostReviewStore) -> None:
    store.record(post_id="p1", comment_count=1, verdict="not_valuable", reason="r1")
    store.record(post_id="p1", comment_count=3, verdict="valuable", reason="r2")
    store.record(post_id="p2", comment_count=1, verdict="not_valuable", reason="other")

    records = store.list_by_post("p1")

    assert [r.verdict for r in records] == ["not_valuable", "valuable"]
    assert store.list_by_post("nonexistent") == []


def test_unmark_ingested_by_entry_flips_back(store: PostReviewStore) -> None:
    """删 entry 时把对应帖子的 ingested 翻回 0，让帖子可被重新捞回审核。"""

    store.record(
        post_id="p1", comment_count=2, verdict="valuable", reason="r",
        knowledge_entry_id="e1",
    )
    store.mark_ingested("e1")
    assert store.has_ingested_post("p1") is True

    affected = store.unmark_ingested_by_entry("e1")

    assert affected == 1
    assert store.has_ingested_post("p1") is False


def test_unmark_ingested_unknown_entry_returns_zero(store: PostReviewStore) -> None:
    assert store.unmark_ingested_by_entry("ghost") == 0


def test_latest_by_entry_returns_most_recent(store: PostReviewStore) -> None:
    """按 entry_id 取最新审核记录，供 approve UI 单查（避开 50 条池上限）。"""

    store.record(
        post_id="p1", comment_count=1, verdict="valuable", reason="old",
        knowledge_entry_id="e1",
    )
    store.record(
        post_id="p1", comment_count=3, verdict="valuable", reason="new",
        knowledge_entry_id="e1",
        supporting_comment_ids=["c-3"],
    )

    latest = store.latest_by_entry("e1")

    assert latest is not None
    assert latest.reason == "new"
    assert latest.supporting_comment_ids == ["c-3"]


def test_latest_by_entry_missing_returns_none(store: PostReviewStore) -> None:
    assert store.latest_by_entry("ghost") is None
