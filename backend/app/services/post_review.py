"""帖子问答的 LLM 审核：把「有价值、有确切答案」的帖子整理成待审核知识条目。

定位见 docs/project-guide：这是「用户贡献问答 → 审核入库」流水线的入口端。
它只负责往管理员审核队列「喂候选」——真正入库由管理员 approve 后触发
（见 app/services/knowledge_ingest.py）。

候选筛选状态机（详见对话设计稿）：
- 已入库（ingested）的帖子是终态，永久跳过；
- 仍有未决 pending 候选的帖子跳过，等管理员处理；
- 从未审过、或上次审核后又有新评论（comment_count 增加）的帖子才进 LLM 审核；
- 只审有评论的帖子（没回复 = 没答案）。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import uuid4

from pydantic import BaseModel

from app.llm.llm_client import LLMClient
from app.persistence.knowledge_store import KnowledgeEntryStore, knowledge_entry_store
from app.persistence.post_review_store import PostReviewStore, post_review_store
from app.persistence.post_store import PostStore, post_store
from app.rag.grounding import DEFAULT_BOARD, VALID_BOARDS

POST_REVIEW_SOURCE = "post_review"


class PostReviewVerdict(BaseModel):
    """LLM 对单个帖子问答的审核结论。"""

    valuable: bool
    reason: str = ""
    question: str = ""
    answer: str = ""
    board: str = DEFAULT_BOARD


@dataclass(frozen=True)
class ReviewRunSummary:
    """一轮审核的统计结果。"""

    scanned: int
    reviewed: int
    valuable: int


REVIEW_PROMPT = """你是华南理工大学校园知识库的内容审核员。下面是一个校园问答帖子及其评论。
请判断这个帖子的「问题 + 评论中的回答」是否构成一条**有价值、事实明确、可以沉淀进校园知识库**的问答。

valuable=true 需同时满足：
- 帖子在问一个具体的、与校园生活相关的问题（不是闲聊、吐槽、找人、表白）；
- 评论里有明确、可信的答案（不是「同问」「不知道」「蹲一个」）；
- 答案具有普遍参考价值（其他同学也可能会问）。

帖子标题：{title}
帖子正文：{content}
评论（按顺序，括号内为点赞数）：
{comments}

只输出 JSON，不要多余文字：
{{
  "valuable": true 或 false,
  "reason": "一句话说明判断理由",
  "question": "若 valuable，把问题整理成简洁清晰的一句话；否则空串",
  "answer": "若 valuable，综合评论给出干净、准确、可直接入库的答案；否则空串",
  "board": "建议板块，从 general/social/dorm/service/library 中选一个"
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
    ) -> None:
        self._llm = llm_client
        self._posts = post_store
        self._reviews = review_store
        self._entries = entry_store

    def run(self, *, limit: int = 500) -> ReviewRunSummary:
        """跑一轮审核，返回统计。LLM 单条失败会跳过该帖、不阻断整轮。"""

        posts = self._posts.list_posts(limit=limit)
        scanned = len(posts)
        reviewed = 0
        valuable = 0

        for post in posts:
            if post.comment_count <= 0:
                continue
            if not self._is_eligible(post):
                continue
            comments = self._posts.list_comments(post.post_id) or []
            verdict = self._review_one(post, comments)
            if verdict is None:  # LLM 失败 → 跳过，下轮再试
                continue
            reviewed += 1
            if verdict.valuable:
                self._record_valuable(post, verdict)
                valuable += 1
            else:
                self._reviews.record(
                    post_id=post.post_id,
                    comment_count=post.comment_count,
                    verdict="not_valuable",
                    reason=verdict.reason,
                )

        return ReviewRunSummary(scanned=scanned, reviewed=reviewed, valuable=valuable)

    def _is_eligible(self, post) -> bool:
        """候选筛选状态机。"""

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
        # 上次审核之后又有新评论才重审
        return post.comment_count > latest.comment_count

    def _record_valuable(self, post, verdict: PostReviewVerdict) -> None:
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
        )

    def _review_one(self, post, comments) -> PostReviewVerdict | None:
        prompt = REVIEW_PROMPT.format(
            title=post.title,
            content=post.content,
            comments=self._format_comments(comments),
        )
        try:
            return self._llm.invoke_json(prompt=prompt, schema=PostReviewVerdict)
        except Exception:
            return None

    @staticmethod
    def _format_comments(comments) -> str:
        lines: list[str] = []
        for comment in comments:
            lines.append(f"- {comment.content}（{comment.like_count} 赞）")
            for reply in getattr(comment, "replies", []) or []:
                lines.append(f"  - 回复：{reply.content}（{reply.like_count} 赞）")
        return "\n".join(lines) if lines else "（无评论）"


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
