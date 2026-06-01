"""PostReviewService 测试：候选筛选状态机 + LLM 判定 + 写库编排。

用 fake 帖子库（只读预设数据）+ 真实 tmp-db 的 review/entry store + FakeLLMClient，
逐条验证设计稿里的状态机分支。
"""

from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import settings as global_settings
from app.llm.llm_client import FakeLLMClient, LLMClient
from app.persistence.knowledge_store import KnowledgeEntryStore
from app.persistence.post_review_store import PostReviewStore
from app.persistence.post_store import PostCommentRecord, PostRecord
from app.services.post_review import PostReviewService, PostReviewVerdict


def _stores(tmp_path: Path) -> tuple[PostReviewStore, KnowledgeEntryStore]:
    config = global_settings.model_copy(
        update={"app_sqlite_path": tmp_path / "app.sqlite3"}
    )
    return PostReviewStore(config=config), KnowledgeEntryStore(config=config)


def _post(post_id: str, *, title: str = "标题", content: str = "正文", comment_count: int = 2) -> PostRecord:
    return PostRecord(
        post_id=post_id,
        board="general",
        title=title,
        content=content,
        author_name="某同学",
        author_user_id="u1",
        created_at="2026-01-01T00:00:00+00:00",
        like_count=0,
        comment_count=comment_count,
        collect_count=0,
        liked_by_me=False,
        collected_by_me=False,
    )


def _comment(content: str, likes: int = 0) -> PostCommentRecord:
    return PostCommentRecord(
        comment_id=f"c-{content}",
        post_id="p1",
        parent_comment_id=None,
        author_name="回复者",
        content=content,
        created_at="2026-01-02T00:00:00+00:00",
        like_count=likes,
        liked_by_me=False,
        reply_count=0,
        replies=[],
    )


class _FakePostStore:
    def __init__(self, posts, comments_by_post=None) -> None:
        self._posts = posts
        self._comments = comments_by_post or {}

    def list_posts(self, *, user_id=None, limit=10):
        return self._posts

    def list_comments(self, post_id, *, user_id=None, sort="default"):
        return self._comments.get(post_id, [])


def _service(tmp_path, *, posts, llm) -> tuple[PostReviewService, PostReviewStore, KnowledgeEntryStore]:
    review_store, entry_store = _stores(tmp_path)
    service = PostReviewService(
        llm_client=llm,
        post_store=posts,
        review_store=review_store,
        entry_store=entry_store,
    )
    return service, review_store, entry_store


def test_run_creates_pending_entry_for_valuable(tmp_path) -> None:
    posts = _FakePostStore([_post("p1", title="体测什么时候")], {"p1": [_comment("第 12 周", 5)]})
    llm = FakeLLMClient(
        default=PostReviewVerdict(
            valuable=True, reason="有确切答案", question="体测时间？", answer="第 12 周", board="service"
        )
    )
    service, review_store, entry_store = _service(tmp_path, posts=posts, llm=llm)

    summary = service.run()

    assert (summary.scanned, summary.reviewed, summary.valuable) == (1, 1, 1)
    listed = entry_store.list(source="post_review")
    assert listed.total == 1
    entry = listed.items[0]
    assert entry.status == "pending"
    assert entry.question == "体测时间？"
    assert entry.answer == "第 12 周"
    latest = review_store.get_latest("p1")
    assert latest is not None
    assert latest.verdict == "valuable"
    assert latest.knowledge_entry_id == entry.id
    assert latest.draft_board == "service"


def test_run_records_not_valuable_without_entry(tmp_path) -> None:
    posts = _FakePostStore([_post("p1")], {"p1": [_comment("同问")]})
    llm = FakeLLMClient(default=PostReviewVerdict(valuable=False, reason="只是闲聊没答案"))
    service, review_store, entry_store = _service(tmp_path, posts=posts, llm=llm)

    summary = service.run()

    assert (summary.reviewed, summary.valuable) == (1, 0)
    assert entry_store.list(source="post_review").total == 0
    latest = review_store.get_latest("p1")
    assert latest is not None
    assert latest.verdict == "not_valuable"
    assert latest.knowledge_entry_id is None


def test_run_skips_posts_without_comments(tmp_path) -> None:
    posts = _FakePostStore([_post("p1", comment_count=0)], {})
    llm = FakeLLMClient(default=PostReviewVerdict(valuable=True, reason="x"))
    service, review_store, _ = _service(tmp_path, posts=posts, llm=llm)

    summary = service.run()

    assert summary.reviewed == 0
    assert review_store.get_latest("p1") is None


def test_run_skips_ingested_posts_even_with_new_comments(tmp_path) -> None:
    posts = _FakePostStore([_post("p1", comment_count=9)], {"p1": [_comment("new")]})
    llm = FakeLLMClient(default=PostReviewVerdict(valuable=True, reason="x", question="q", answer="a"))
    service, review_store, entry_store = _service(tmp_path, posts=posts, llm=llm)
    # 预置：已审并入库（终态）
    entry_store.create(entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="approved")
    review_store.record(post_id="p1", comment_count=2, verdict="valuable", reason="r", knowledge_entry_id="e1")
    review_store.mark_ingested("e1")

    summary = service.run()

    assert summary.reviewed == 0


def test_run_skips_when_pending_candidate_exists(tmp_path) -> None:
    posts = _FakePostStore([_post("p1", comment_count=9)], {"p1": [_comment("new")]})
    llm = FakeLLMClient(default=PostReviewVerdict(valuable=True, reason="x", question="q", answer="a"))
    service, review_store, entry_store = _service(tmp_path, posts=posts, llm=llm)
    # 预置：上次判 valuable，条目仍 pending（管理员还没处理）
    entry_store.create(entry_id="e1", question="q", answer="a", keywords=[], source="post_review", status="pending")
    review_store.record(post_id="p1", comment_count=2, verdict="valuable", reason="r", knowledge_entry_id="e1")

    summary = service.run()

    assert summary.reviewed == 0


def test_run_rereviews_after_new_comments_when_last_not_valuable(tmp_path) -> None:
    posts = _FakePostStore([_post("p1", comment_count=5)], {"p1": [_comment("现在有答案了")]})
    llm = FakeLLMClient(default=PostReviewVerdict(valuable=True, reason="现在有价值", question="q", answer="a"))
    service, review_store, _ = _service(tmp_path, posts=posts, llm=llm)
    # 预置：上次判没价值，评论数 2
    review_store.record(post_id="p1", comment_count=2, verdict="not_valuable", reason="当时没答案")

    summary = service.run()

    assert (summary.reviewed, summary.valuable) == (1, 1)


def test_run_skips_when_all_comments_already_reviewed(tmp_path) -> None:
    """评论级增量：已审过的评论不再重复审，没新评论时整轮 LLM 0 调用。"""

    posts = _FakePostStore([_post("p1", comment_count=1)], {"p1": [_comment("x")]})
    llm = FakeLLMClient(default=PostReviewVerdict(valuable=True, reason="x", question="q", answer="a"))
    service, review_store, _ = _service(tmp_path, posts=posts, llm=llm)
    # 预置：这条 c-x 已经在上一轮被审过了
    review_store.record(
        post_id="p1",
        comment_count=1,
        verdict="not_valuable",
        reason="上轮就这条",
        reviewed_comment_ids=["c-x"],
    )

    summary = service.run()

    assert summary.reviewed == 0


def test_run_only_reviews_new_comments_after_rejected_entry(tmp_path) -> None:
    """rejected entry 之后新增评论：LLM 只看新评论、不重复消耗旧评论。"""

    # 已审评论 c-old；新评论 c-new
    new_comment = _comment("现在有答案了")
    posts = _FakePostStore([_post("p1", comment_count=2)], {"p1": [new_comment]})
    captured: list[str] = []

    class _SpyLLM(LLMClient):
        def invoke_json(self, *, prompt, schema):
            captured.append(prompt)
            return PostReviewVerdict(
                valuable=True, reason="新评论有价值", question="q", answer="a",
                supporting_comment_ids=["c-现在有答案了"],
            )

    service, review_store, _ = _service(tmp_path, posts=posts, llm=_SpyLLM())
    # 预置：上轮判 not_valuable，已审 c-old；entry 不建（rejected 等价场景）
    review_store.record(
        post_id="p1", comment_count=1, verdict="not_valuable", reason="老评论没用",
        reviewed_comment_ids=["c-old"],
    )

    summary = service.run()

    assert summary.reviewed == 1
    prompt = captured[0]
    assert "c-现在有答案了" in prompt
    assert "c-old" not in prompt  # 已审评论不重复送进 LLM
    assert "老评论没用" in prompt  # 上轮 reason 作为上下文进 prompt


def test_record_stores_reviewed_and_classification(tmp_path) -> None:
    """run() 把 reviewed_comment_ids + supporting/ignored 写进审核记录。"""

    posts = _FakePostStore(
        [_post("p1", comment_count=3)],
        {"p1": [_comment("蹲"), _comment("呵呵"), _comment("杜卿只要平时做得好就给的高")]},
    )
    llm = FakeLLMClient(
        default=PostReviewVerdict(
            valuable=True, reason="r", question="q", answer="a",
            supporting_comment_ids=["c-杜卿只要平时做得好就给的高"],
            ignored_comment_ids=["c-蹲", "c-呵呵"],
        )
    )
    service, review_store, _ = _service(tmp_path, posts=posts, llm=llm)

    service.run()

    latest = review_store.get_latest("p1")
    assert latest is not None
    assert set(latest.reviewed_comment_ids) == {"c-蹲", "c-呵呵", "c-杜卿只要平时做得好就给的高"}
    assert latest.supporting_comment_ids == ["c-杜卿只要平时做得好就给的高"]
    assert set(latest.ignored_comment_ids) == {"c-蹲", "c-呵呵"}


def test_get_status_initial_returns_idle(tmp_path) -> None:
    """从未跑过时 get_status: running=False，没有 last_*。"""

    posts = _FakePostStore([], {})
    service, _, _ = _service(
        tmp_path, posts=posts,
        llm=FakeLLMClient(default=PostReviewVerdict(valuable=False)),
    )
    status = service.get_status()
    assert status.running is False
    assert status.last_run_at is None
    assert status.last_summary is None
    assert status.last_error is None


def test_run_updates_status_summary(tmp_path) -> None:
    """跑完一轮后 last_run_at + last_summary 被填上；running 回到 False。"""

    posts = _FakePostStore([_post("p1")], {"p1": [_comment("c")]})
    service, _, _ = _service(
        tmp_path, posts=posts,
        llm=FakeLLMClient(default=PostReviewVerdict(valuable=False, reason="r")),
    )
    service.run()
    status = service.get_status()
    assert status.running is False
    assert status.last_run_at is not None
    assert status.last_summary is not None
    assert status.last_summary.scanned == 1


def test_run_records_last_error_on_exception(tmp_path) -> None:
    """run 内部抛出（非 per-post LLM 失败）：last_error 被填，异常透传，running 回到 False。"""

    class _BoomPostStore:
        def list_posts(self, *, user_id=None, limit=10):
            raise RuntimeError("post store gone")

    service, _, _ = _service(
        tmp_path, posts=_BoomPostStore(),
        llm=FakeLLMClient(default=PostReviewVerdict(valuable=False)),
    )
    try:
        service.run()
    except RuntimeError:
        pass
    status = service.get_status()
    assert status.running is False
    assert status.last_error is not None
    assert "post store gone" in status.last_error
    assert status.last_summary is None  # 没成功过


def test_classifier_caps_to_real_ids_and_treats_leftover_as_ignored(tmp_path) -> None:
    """LLM 编造的 id 被丢弃，未分类的评论自动并入 ignored（闭包断言）。"""

    posts = _FakePostStore(
        [_post("p1", comment_count=2)], {"p1": [_comment("a"), _comment("b")]}
    )
    llm = FakeLLMClient(
        default=PostReviewVerdict(
            valuable=False, reason="r",
            supporting_comment_ids=["c-a", "c-fake"],  # c-fake 不存在
            ignored_comment_ids=[],  # 漏分了 c-b
        )
    )
    service, review_store, _ = _service(tmp_path, posts=posts, llm=llm)

    service.run()

    latest = review_store.get_latest("p1")
    assert latest is not None
    assert latest.supporting_comment_ids == ["c-a"]  # 编造的被丢
    assert latest.ignored_comment_ids == ["c-b"]  # 漏分的并入 ignored


def test_llm_failure_skips_post_without_record(tmp_path) -> None:
    class _BoomLLM(LLMClient):
        def invoke_json(self, *, prompt, schema):
            raise RuntimeError("boom")

    posts = _FakePostStore([_post("p1")], {"p1": [_comment("x")]})
    service, review_store, _ = _service(tmp_path, posts=posts, llm=_BoomLLM())

    summary = service.run()

    assert summary.reviewed == 0
    assert review_store.get_latest("p1") is None
