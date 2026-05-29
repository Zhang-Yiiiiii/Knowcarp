"""Helpers for generating one concise title for a new conversation."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from app.llm.llm_client import LLMClient
from app.utils.text_utils import truncate_text

_MAX_TITLE_LENGTH = 20
_WRAPPING_QUOTES = "\"'《》「」『』“”‘’"
_TITLE_PROMPT = """你是校园问答系统的会话标题生成器。请根据用户的第一条提问，生成一个简洁、自然、适合作为会话列表标题的中文短标题。

输出要求：
- 只概括用户问题本身，不补充知识库中不存在的新信息
- 8 到 18 个字优先，最长不要超过 20 个字
- 避免使用“请问”“想问一下”“帮我看看”这类口语前缀
- 不要输出书名号、引号、序号、解释性句子

严格只输出 JSON，格式：{{"title": "..."}}

<question>
{question}
</question>"""


class ConversationTitleResult(BaseModel):
    """Structured title response returned by the LLM."""

    title: str = Field(min_length=2, max_length=40)


def generate_conversation_title(
    question: str,
    llm_client: LLMClient | None,
) -> str:
    """Generate one title for a new conversation with fallback protection."""

    fallback_title = build_fallback_conversation_title(question)
    if llm_client is None:
        return fallback_title

    prompt = _TITLE_PROMPT.format(question=question.strip())
    try:
        result = llm_client.invoke_json(
            prompt=prompt,
            schema=ConversationTitleResult,
        )
    except Exception:  # noqa: BLE001 - 任何失败都必须回退，不影响主问答链路。
        return fallback_title

    cleaned_title = clean_conversation_title(result.title)
    if cleaned_title is None:
        return fallback_title
    return cleaned_title


def build_fallback_conversation_title(question: str) -> str:
    """Keep the legacy title rule as the fallback for unsupported cases."""

    return truncate_text(question, limit=80)


def clean_conversation_title(title: str) -> str | None:
    """Normalize the LLM output title and reject unusable values."""

    if not title:
        return None
    cleaned = title.strip().strip(_WRAPPING_QUOTES).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = cleaned.rstrip("。.!！?？~～ ")
    if len(cleaned) < 2 or len(cleaned) > _MAX_TITLE_LENGTH:
        return None
    return cleaned
