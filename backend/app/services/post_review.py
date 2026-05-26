"""帖子问答的 LLM 审核：把「有价值、有确切答案」的帖子整理成待审核知识条目。

定位见 docs/project-guide：这是「用户贡献问答 → 审核入库」流水线的入口端。
它只负责往管理员审核队列「喂候选」——真正入库由管理员 approve 后触发
（见 app/services/knowledge_ingest.py）。

候选筛选状态机（详见对话设计稿）：
- 已入库（ingested）的帖子是终态，永久跳过；
- 仍有未决 pending 候选的帖子跳过，等管理员处理；
- 帖子里**有未被任何一轮 LLM 审核覆盖过的评论**才 eligible（不再按 comment_count
  增量触发，避免重复消耗已审评论；旧评论已被审过的不重复送 LLM）；
- 只审有评论的帖子（没回复 = 没答案）。

LLM 调用粒度：每个 eligible 帖子调一次 LLM；prompt 里**只**放未审评论 + 上一轮的
整体判定理由（如果有）作为上下文。LLM 输出 supporting / ignored 评论的 comment_id
分类，写入审核记录便于人类核对、approve 时把 supporting 评论标为「精选」。
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import BaseModel

from app.llm.llm_client import LLMClient
from app.persistence.knowledge_store import KnowledgeEntryStore, knowledge_entry_store
from app.persistence.post_review_store import PostReviewStore, post_review_store
from app.persistence.post_store import PostStore, post_store
from app.rag.grounding import DEFAULT_BOARD, VALID_BOARDS

POST_REVIEW_SOURCE = "post_review"


class PostReviewVerdict(BaseModel):
    """LLM 对单个帖子问答的审核结论。

    supporting / ignored 用稳定的 comment_id 串而非 index，跨次审核都能引用回
    具体评论；list 容忍 LLM 偶尔返回的字符串以外的值（用 str() 转）。
    """

    valuable: bool
    reason: str = ""
    question: str = ""
    answer: str = ""
    board: str = DEFAULT_BOARD
    supporting_comment_ids: list[str] = []
    ignored_comment_ids: list[str] = []


@dataclass(frozen=True)
class ReviewRunSummary:
    """一轮审核的统计结果。"""

    scanned: int
    reviewed: int
    valuable: int


@dataclass(frozen=True)
class PostReviewRunStatus:
    """供 admin 后台展示的运行时状态。"""

    running: bool
    last_run_at: datetime | None
    last_summary: ReviewRunSummary | None
    last_error: str | None
    interval_seconds: float


REVIEW_PROMPT = """你是华南理工大学校园知识库的内容审核员。下面是一个校园问答帖子和**这一轮需要你判定的新评论**。
请判断这个帖子的「问题 + 评论中的回答」是否构成一条**有价值、事实明确、可以沉淀进校园知识库**的问答。

valuable=true 需同时满足：
- 帖子在问一个具体的、与校园生活相关的问题（不是闲聊、吐槽、找人、表白）；
- 评论里有明确、可信的答案（不是「同问」「不知道」「蹲一个」）；
- 答案具有普遍参考价值（其他同学也可能会问）。

帖子标题：{title}
帖子正文：{content}
{previous_context}
本轮新评论（每条前面方括号里是 comment_id，必须用它来引用）：
{comments}

请把每条评论分类：
- supporting_comment_ids：你综合答案时**真正采纳**的评论 id；
- ignored_comment_ids：你判为噪音/无关/重复的评论 id。
两个列表合起来应等于本轮全部新评论；不要漏、也不要瞎编。

只输出 JSON，不要多余文字：
{{
  "valuable": true 或 false,
  "reason": "一句话说明判断理由（会出现在管理员面板，要写得让人能看懂）",
  "question": "若 valuable，把问题整理成简洁清晰的一句话；否则空串",
  "answer": "若 valuable，综合 supporting 评论给出干净、准确、可直接入库的答案；否则空串",
  "board": "建议板块，从 general/social/dorm/service/library 中选一个",
  "supporting_comment_ids": ["comment-xxx", ...],
  "ignored_comment_ids": ["comment-yyy", ...]
}}"""


class PostReviewService:
    """扫描帖子、调 LLM 审核、把有价值的写入待审核知识条目。"""

    def __init__(
        self,
        *,
        llm_client: LLMClient,
        post_store: PostStore = post_store,
        review_store: PostReviewStore = post_review_store,
        entry_store: KnowledgeEntryStore = knowledge_entry_store,
        interval_seconds: float = 0.0,
    ) -> None:
        self._llm = llm_client
        self._posts = post_store
        self._reviews = review_store
        self._entries = entry_store
        # 运行时状态（lifespan 后台任务 + 手动 /run 共享同一实例，用 lock 守状态）
        self._status_lock = threading.RLock()
        self._running = False
        self._last_run_at: datetime | None = None
        self._last_summary: ReviewRunSummary | None = None
        self._last_error: str | None = None
        self._interval_seconds = interval_seconds

    def get_status(self) -> PostReviewRunStatus:
        """返回最近一次运行的快照。供 admin 后台 status 接口。"""

        with self._status_lock:
            return PostReviewRunStatus(
                running=self._running,
                last_run_at=self._last_run_at,
                last_summary=self._last_summary,
                last_error=self._last_error,
                interval_seconds=self._interval_seconds,
            )

    def run(self, *, limit: int = 500) -> ReviewRunSummary:
        """跑一轮审核，返回统计。LLM 单条失败会跳过该帖、不阻断整轮。

        会更新内部状态字段：开始时 ``running=True``；结束时记录 ``last_run_at`` +
        ``last_summary`` 或 ``last_error``。整轮异常（非 per-post 的 LLM 失败）
        会被原样抛出但状态仍正确写回。
        """

        with self._status_lock:
            self._running = True
            self._last_error = None
        try:
            summary = self._do_run(limit=limit)
            with self._status_lock:
                self._last_run_at = datetime.now(timezone.utc)
                self._last_summary = summary
            return summary
        except Exception as exc:  # noqa: BLE001
            with self._status_lock:
                self._last_run_at = datetime.now(timezone.utc)
                self._last_error = str(exc) or exc.__class__.__name__
            raise
        finally:
            with self._status_lock:
                self._running = False

    def _do_run(self, *, limit: int = 500) -> ReviewRunSummary:
        """run 的实际工作；分离出来让 run 只负责状态记账。"""

        posts = self._posts.list_posts(limit=limit)
        scanned = len(posts)
        reviewed = 0
        valuable = 0

        for post in posts:
            if post.comment_count <= 0:
                continue
            if not self._is_eligible(post):
                continue
            all_comments = self._posts.list_comments(post.post_id) or []
            unreviewed = self._unreviewed_comments(post.post_id, all_comments)
            if not unreviewed:
                # 评论都被审过了（含 reply）→ 本轮跳过；不消耗 LLM 也不写记录
                continue
            previous_summary = self._previous_summary(post.post_id)
            verdict = self._review_one(post, unreviewed, previous_summary)
            if verdict is None:  # LLM 失败 → 跳过，下轮再试
                continue
            reviewed += 1
            reviewed_ids = [c.comment_id for c in unreviewed]
            supporting, ignored = self._classify(verdict, reviewed_ids)
            if verdict.valuable:
                self._record_valuable(post, verdict, reviewed_ids, supporting, ignored)
                valuable += 1
            else:
                self._reviews.record(
                    post_id=post.post_id,
                    comment_count=post.comment_count,
                    verdict="not_valuable",
                    reason=verdict.reason,
                    reviewed_comment_ids=reviewed_ids,
                    supporting_comment_ids=supporting,
                    ignored_comment_ids=ignored,
                )

        return ReviewRunSummary(scanned=scanned, reviewed=reviewed, valuable=valuable)

    def _is_eligible(self, post) -> bool:
        """候选筛选状态机。

        是否真的"有未审评论"由 run() 算 `_unreviewed_comments` 再确认；这里只负责
        排除「终态/有未决 pending 候选」这两类即可。
        """

        if self._reviews.has_ingested_post(post.post_id):
            return False  # 终态：已入库，即便有新评论也不再审
        latest = self._reviews.get_latest(post.post_id)
        if latest is None:
            return True  # 从未审核
        # 仍有未决 pending 候选 → 等管理员处理完再说
        if latest.verdict == "valuable" and latest.knowledge_entry_id:
            entry = self._entries.get(latest.knowledge_entry_id)
            if entry is not None and entry.status == "pending":
                return False
        return True

    def _unreviewed_comments(self, post_id: str, comments: list) -> list:
        """所有顶层评论 + 回复里，没被任何一轮 reviewed_comment_ids 覆盖过的那些。"""

        reviewed: set[str] = set()
        for record in self._reviews.list_by_post(post_id):
            reviewed.update(record.reviewed_comment_ids)

        unreviewed = []
        for comment in comments:
            if comment.comment_id not in reviewed:
                unreviewed.append(comment)
            for reply in getattr(comment, "replies", []) or []:
                if reply.comment_id not in reviewed:
                    unreviewed.append(reply)
        return unreviewed

    def _previous_summary(self, post_id: str) -> str | None:
        """上一轮的整体 reason，作为重审时的上下文摘要。"""

        latest = self._reviews.get_latest(post_id)
        return latest.reason if latest and latest.reason else None

    @staticmethod
    def _classify(
        verdict: PostReviewVerdict, reviewed_ids: list[str]
    ) -> tuple[list[str], list[str]]:
        """把 LLM 返回的分类 cap 在本轮真实评论 id 里，避免它瞎编。"""

        reviewed_set = set(reviewed_ids)
        supporting = [cid for cid in verdict.supporting_comment_ids if cid in reviewed_set]
        ignored = [cid for cid in verdict.ignored_comment_ids if cid in reviewed_set]
        # LLM 可能漏分类：剩下的归入 ignored，便于上层做闭包断言
        classified = set(supporting) | set(ignored)
        leftover = [cid for cid in reviewed_ids if cid not in classified]
        return supporting, ignored + leftover

    def _record_valuable(
        self,
        post,
        verdict: PostReviewVerdict,
        reviewed_ids: list[str],
        supporting: list[str],
        ignored: list[str],
    ) -> None:
        board = verdict.board if verdict.board in VALID_BOARDS else DEFAULT_BOARD
        question = (verdict.question or post.title).strip()
        answer = verdict.answer.strip()
        entry = self._entries.create(
            entry_id=uuid4().hex[:12],
            question=question,
            answer=answer,
            keywords=[],
            source=POST_REVIEW_SOURCE,
            status="pending",
            created_by=f"post-review:{post.post_id}",
        )
        self._reviews.record(
            post_id=post.post_id,
            comment_count=post.comment_count,
            verdict="valuable",
            reason=verdict.reason,
            draft_title=question,
            draft_content=answer,
            draft_board=board,
            knowledge_entry_id=entry.id,
            reviewed_comment_ids=reviewed_ids,
            supporting_comment_ids=supporting,
            ignored_comment_ids=ignored,
        )

    def _review_one(
        self, post, comments, previous_summary: str | None
    ) -> PostReviewVerdict | None:
        prompt = REVIEW_PROMPT.format(
            title=post.title,
            content=post.content,
            previous_context=(
                f"（上一轮判定理由：{previous_summary}）\n" if previous_summary else ""
            ),
            comments=self._format_comments(comments),
        )
        try:
            return self._llm.invoke_json(prompt=prompt, schema=PostReviewVerdict)
        except Exception:
            return None

    @staticmethod
    def _format_comments(comments) -> str:
        """评论按 comment_id 编号；LLM 必须用 id 引用，跨次审核稳定可追溯。"""

        if not comments:
            return "（无未审评论）"
        return "\n".join(
            f"- [{c.comment_id}] {c.content}（{c.like_count} 赞）" for c in comments
        )


LOGGER = logging.getLogger(__name__)

# 帖子审核比排行榜更低频，默认每 6 小时一轮（手动触发不受此限）
DEFAULT_REVIEW_INTERVAL_SECONDS = 6 * 60 * 60


async def post_review_loop(
    *,
    run_once: Callable[[], Awaitable[None]],
    interval_seconds: float = DEFAULT_REVIEW_INTERVAL_SECONDS,
) -> None:
    """无限循环：跑一轮审核后 sleep，重复。单轮异常仅 log、不退出循环。

    设计为接受 ``run_once`` 回调（已绑定 service），方便测试注入 Fake；
    生产由 main.lifespan 拼装。
    """

    while True:
        try:
            await run_once()
        except Exception:  # noqa: BLE001 — 全 catch 防循环退出
            LOGGER.exception("post-review background run failed")
        await asyncio.sleep(interval_seconds)
