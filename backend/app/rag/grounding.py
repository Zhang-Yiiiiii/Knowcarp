"""Grounding evaluation: decide whether an answer is backed by retrieval.

Used by the chat agent to power the frontend "contribute this question to the
post board" card. The retrieval score alone cannot tell "found" from "missing"
(a topically related but answer-less question scores just as high), so the
decision is made by the LLM reading the retrieved snippets, with a low-score
floor as a cheap shortcut that skips the LLM call when nothing relevant exists.
"""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage

from app.config import Settings, settings
from app.llm import ChatModelFactory
from app.models.schemas import ContributionSuggestion, GroundingInfo
from app.reco.sanitizer import sanitize

# 与前端发布表单一致的板块取值；LLM 给出的非法板块回退到综合板块。
VALID_BOARDS = {"general", "social", "dorm", "service", "library"}
DEFAULT_BOARD = "general"
# 实测标定：库内问题 top score 最低约 0.41，低于该地板基本是完全无关，
# 直接判没找到、跳过一次 LLM 调用。0.35 以下不会误伤真实命中。
SCORE_FLOOR = 0.35
TITLE_LIMIT = 40
CONTENT_LIMIT = 1500
SNIPPET_LIMIT = 300

_CHAT_ONLY_PATTERN = re.compile(
    r"^("
    r"谢谢|感谢|好的|知道了|明白了|收到|ok|okay|"
    r"你(真|好|是).{0,6}|"
    r"早安?|晚安?|早上好|晚上好|中午好|下午好|"
    r"拜拜|再见|bye|"
    r"哈哈+|呵呵+|嘻嘻+|嘿嘿+|"
    r"垃圾|废物|滚|sb|傻[逼比叉]|卧槽|我[操草艹靠]|妈的|fuck|shit|"
    r"[你我他她它]是谁|你叫什么|你是什么|你能做什么|你会什么"
    r")[\s？?！!。~～,.，]*$",
    re.IGNORECASE,
)

GROUNDING_SYSTEM_PROMPT = (
    "你是华南理工大学校园问答系统的『证据判定器』。给你用户问题和系统从校园知识库"
    "检索到的片段，请严格判断：这些片段是否包含足以确切回答该问题的信息。\n\n"
    "## 判定规则\n"
    "1. 片段主题相关不等于含有答案；只要片段没有给出问题所需的具体事实，"
    "就判定为没有找到，绝不能编造。\n"
    "2. **重要：以下情况一律判定 answer_found=true（即不触发发帖）：**\n"
    "   - 闲聊、打招呼、寒暄（如：你好、在吗、谢谢、早安）\n"
    "   - 对系统的评价或反馈（如：你真厉害、回答得不错、垃圾）\n"
    "   - 情绪宣泄、辱骂、无意义发泄\n"
    "   - 与校园生活/学习/服务完全无关的问题（如娱乐八卦、游戏攻略）\n"
    "   - 含义不明确、无法构成有效求助的碎片文字\n"
    "   这些不是知识库缺失，而是本就不适合发帖求助的内容。\n"
    "3. 只有当用户提出了一个**具体的、与校园生活/学习/服务相关的事实性问题**，"
    "且知识库片段确实未能提供答案时，才判定 answer_found=false。\n\n"
    "只输出一个 JSON 对象，不要任何额外文字或代码块标记，格式：\n"
    '{"answer_found": true 或 false, "post_draft": null 或 '
    '{"title": "不超过40字的问题式标题", "content": "面向同学的求助正文", '
    '"board": "general|library|dorm|service|social"}}\n'
    "answer_found 为 false 时 post_draft 必填，用于把该问题发到校园帖子板块向同学求助；"
    "answer_found 为 true 时 post_draft 必须为 null。"
)


class GroundingEvaluator:
    """Judge whether retrieved snippets actually answer the user question."""

    def __init__(
        self,
        config: Settings = settings,
        chat_model: Any | None = None,
        score_floor: float = SCORE_FLOOR,
    ) -> None:
        """Store settings and the optional chat model used for judging.

        Args:
            config: Runtime settings used to build the chat model on demand.
            chat_model: Optional prebuilt chat model for tests or overrides.
            score_floor: Top score below which the answer is judged missing
                without calling the LLM.
        """

        self._config = config
        self._chat_model = chat_model
        self._score_floor = score_floor

    def evaluate(
        self,
        question: str,
        documents: list[Document],
    ) -> GroundingInfo:
        """Return grounding info for one answered question.

        Args:
            question: The user question being answered.
            documents: Retrieved documents whose metadata may carry ``score``.

        Returns:
            Grounding info. ``answer_found=False`` carries a post draft; if the
            judgement cannot be made it falls back to ``answer_found=True`` so
            the frontend does not nag the user with a contribution card.
        """

        if not self._is_postworthy(question):
            return GroundingInfo(answer_found=True, top_score=self._top_score(documents))

        top_score = self._top_score(documents)

        if top_score is not None and top_score < self._score_floor:
            return GroundingInfo(
                answer_found=False,
                top_score=top_score,
                contribution_suggestion=self._fallback_suggestion(question),
            )

        try:
            found, draft = self._judge_with_llm(question, documents)
        except (
            Exception
        ):  # noqa: BLE001 - judging is best-effort; stay quiet on failure.
            return GroundingInfo(answer_found=True, top_score=top_score)

        if found:
            return GroundingInfo(answer_found=True, top_score=top_score)

        return GroundingInfo(
            answer_found=False,
            top_score=top_score,
            contribution_suggestion=draft or self._fallback_suggestion(question),
        )

    @staticmethod
    def _is_postworthy(question: str) -> bool:
        """Rule-based pre-filter: return False for messages unfit for posting."""

        result = sanitize(question)
        if not result.accepted:
            return False
        cleaned = result.cleaned
        if _CHAT_ONLY_PATTERN.match(cleaned):
            return False
        return True

    def _top_score(self, documents: list[Document]) -> float | None:
        """Return the highest numeric retrieval score, or ``None`` if absent."""

        scores = [
            float(doc.metadata["score"])
            for doc in documents
            if isinstance(doc.metadata.get("score"), (int, float))
        ]
        return max(scores) if scores else None

    def _judge_with_llm(
        self,
        question: str,
        documents: list[Document],
    ) -> tuple[bool, ContributionSuggestion | None]:
        """Ask the LLM whether the snippets answer the question."""

        context = self._format_context(documents)
        user = f"用户问题：{question}\n\n检索到的知识库片段：\n{context}"
        response = self._get_chat_model().invoke(
            [
                SystemMessage(content=GROUNDING_SYSTEM_PROMPT),
                HumanMessage(content=user),
            ]
        )
        data = self._parse_json(self._flatten_content(response.content))
        found = bool(data.get("answer_found"))
        if found:
            return True, None
        return False, self._suggestion_from_payload(data.get("post_draft"), question)

    def _suggestion_from_payload(
        self,
        payload: Any,
        question: str,
    ) -> ContributionSuggestion:
        """Normalize an LLM post-draft payload into a valid suggestion."""

        if not isinstance(payload, dict):
            return self._fallback_suggestion(question)

        title = str(payload.get("title") or question).strip()[:TITLE_LIMIT]
        content = str(payload.get("content") or "").strip()[:CONTENT_LIMIT]
        board = str(payload.get("board") or "").strip().lower()
        if board not in VALID_BOARDS:
            board = DEFAULT_BOARD
        if not title or not content:
            return self._fallback_suggestion(question)
        return ContributionSuggestion(title=title, content=content, board=board)

    def _fallback_suggestion(self, question: str) -> ContributionSuggestion:
        """Build a default求助 draft from the raw question."""

        title = question.strip()[:TITLE_LIMIT] or "求助：一个校园问题"
        content = (
            f"我在博学小鲤问了「{question.strip()}」，"
            "但 AI 没能在校园知识库里找到确切答案。"
            "有了解情况的同学麻烦帮忙解答一下，谢谢～"
        )[:CONTENT_LIMIT]
        return ContributionSuggestion(
            title=title,
            content=content,
            board=DEFAULT_BOARD,
        )

    def _format_context(self, documents: list[Document]) -> str:
        """Render retrieved documents into judge-facing context text."""

        lines: list[str] = []
        for index, doc in enumerate(documents, start=1):
            score = doc.metadata.get("score")
            score_str = (
                f"{float(score):.3f}" if isinstance(score, (int, float)) else "NA"
            )
            text = (doc.page_content or "").strip().replace("\n", " ")
            lines.append(f"[片段{index} score={score_str}] {text[:SNIPPET_LIMIT]}")
        return "\n".join(lines) if lines else "（无检索片段）"

    def _parse_json(self, raw: str) -> dict[str, Any]:
        """Parse a JSON object out of the model output, tolerating fences."""

        text = raw.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:]
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("判定结果不是 JSON 对象。")
        return parsed

    def _flatten_content(self, content: Any) -> str:
        """Flatten LangChain message content into plain text."""

        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = [
                item if isinstance(item, str) else str(item.get("text", ""))
                for item in content
                if isinstance(item, (str, dict))
            ]
            return "".join(parts)
        return str(content)

    def _get_chat_model(self) -> Any:
        """Build and cache the chat model used for judging."""

        if self._chat_model is None:
            self._chat_model = ChatModelFactory(self._config).build()
        return self._chat_model
