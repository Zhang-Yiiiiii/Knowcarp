"""Phase 2 集成测试：同人去重 / 时间衰减 / 标题粘性 在 pipeline 端到端生效。"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import settings as global_settings
from app.llm.llm_client import LLMClient
from app.persistence.conversation_store import ConversationStore
from app.persistence.snapshot_store import SnapshotStore
from app.reco.pii import PiiJudgment
from app.reco.pipeline_llm import LeaderboardPipeline
from app.reco.tag_cluster import TagJudgment
from app.reco.title import TitleResult

NOW = datetime(2026, 5, 23, 12, 0, 0, tzinfo=timezone.utc)


def _extract_user_text(prompt: str) -> str:
    """从 prompt 的最后一个 <text>...</text> 中取出真实用户输入。

    取最后一个块，避免被模板说明里可能出现的 <text> 字样干扰。
    """

    import re

    matches = re.findall(r"<text>\s*(.*?)\s*</text>", prompt, re.DOTALL)
    return matches[-1] if matches else ""


class _ScriptedClient(LLMClient):
    """按 schema + **<text> 内的真实用户输入**返回确定性响应。

    只看 <text> 块（而非整个 prompt），避免撞上 PII/Tag prompt 模板里的
    举例文字（如模板里就含"手机号""图书馆几点关门"等）。
    """

    def __init__(self):
        self.title_calls = 0

    def invoke_json(self, *, prompt, schema):
        name = schema.__name__
        if name == "PiiJudgment":
            text = _extract_user_text(prompt)
            return PiiJudgment(is_pii="手机号" in text or "张三" in text)
        if name == "TagJudgment":
            text = _extract_user_text(prompt)
            if "关门" in text or "闭馆" in text:
                return TagJudgment(entity="图书馆", event="关门时间")
            if "开门" in text:
                return TagJudgment(entity="图书馆", event="开门时间")
            if "菜价" in text:
                return TagJudgment(entity="食堂", event="菜价")
            return TagJudgment(entity="通用", event="其它")
        if name == "TitleResult":
            self.title_calls += 1
            # 标题 prompt 用 "实体：X" 标签字段判断（模板里这是结构化字段）
            if "实体：图书馆" in prompt and "事件/动作：关门时间" in prompt:
                return TitleResult(title="图书馆几点关门", source="selected")
            if "实体：图书馆" in prompt and "事件/动作：开门时间" in prompt:
                return TitleResult(title="图书馆几点开门", source="selected")
            if "实体：食堂" in prompt:
                return TitleResult(title="食堂菜价", source="rewritten")
            return TitleResult(title="占位标题", source="rewritten")
        raise AssertionError(name)


@pytest.fixture
def env(tmp_path):
    config = global_settings.model_copy(
        update={"app_sqlite_path": tmp_path / "app.sqlite3"}
    )
    return ConversationStore(config=config), SnapshotStore(config=config)


def _save(store, *, conv, user, content, when):
    store.save_turn(
        conversation_id=conv,
        user_id=user,
        knowledge_base_id="kb",
        user_message_id=f"m-{conv}-u",
        user_content=content,
        user_created_at=when,
        assistant_message_id=f"m-{conv}-a",
        assistant_content="(ans)",
        assistant_created_at=when + timedelta(seconds=1),
        mode="rag+llm",
        sources=[],
    )


def test_same_user_repeated_question_counts_once(env):
    """同一用户把同一问题问 5 次，count 只算 1（同人去重）。"""

    conv_store, snap_store = env
    for i in range(5):
        _save(
            conv_store,
            conv=f"c{i}",
            user="spammer",
            content="图书馆几点关门？",
            when=NOW - timedelta(hours=1, minutes=i),
        )
    pipeline = LeaderboardPipeline(
        llm=_ScriptedClient(),
        conversation_store=conv_store,
        snapshot_store=snap_store,
        clock=lambda: NOW,
    )
    pipeline.compute(window="daily", limit=10)
    snap = snap_store.load("daily")
    assert len(snap.items) == 1
    assert snap.items[0].count == 1  # 刷榜被去重


def test_different_users_same_question_counts_each(env):
    """不同用户问同一问题，count 累加（真实热度）。"""

    conv_store, snap_store = env
    for u in ["a", "b", "c"]:
        _save(conv_store, conv=f"c{u}", user=u, content="图书馆几点关门？", when=NOW - timedelta(hours=1))
    pipeline = LeaderboardPipeline(
        llm=_ScriptedClient(),
        conversation_store=conv_store,
        snapshot_store=snap_store,
        clock=lambda: NOW,
    )
    pipeline.compute(window="daily", limit=10)
    snap = snap_store.load("daily")
    assert snap.items[0].count == 3


def test_title_stickiness_reuses_previous_title(env):
    """第二次计算时，已有标题的话题不再调 LLM 重写（标题粘性）。"""

    conv_store, snap_store = env
    for u in ["a", "b"]:
        _save(conv_store, conv=f"c{u}", user=u, content="图书馆几点关门？", when=NOW - timedelta(hours=1))

    client = _ScriptedClient()
    pipeline = LeaderboardPipeline(
        llm=client,
        conversation_store=conv_store,
        snapshot_store=snap_store,
        clock=lambda: NOW,
    )
    # 第一次：生成标题，title_calls 增加
    pipeline.compute(window="daily", limit=10)
    first_title_calls = client.title_calls
    assert first_title_calls >= 1

    # 再加一个用户问同一话题（簇还在，标签不变）
    _save(conv_store, conv="cX", user="x", content="图书馆什么时候闭馆", when=NOW - timedelta(minutes=30))

    # 第二次：标题应复用，不再调 LLM
    pipeline.compute(window="daily", limit=10)
    assert client.title_calls == first_title_calls  # 没有新增 LLM 标题调用

    snap = snap_store.load("daily")
    assert snap.items[0].representative == "图书馆几点关门"  # 标题保持稳定
    assert snap.items[0].count == 3  # 新用户计入


def test_pii_question_excluded_end_to_end(env):
    """含 PII 的问题不进榜。"""

    conv_store, snap_store = env
    _save(conv_store, conv="c1", user="a", content="张三的手机号是多少", when=NOW - timedelta(hours=1))
    _save(conv_store, conv="c2", user="b", content="图书馆几点关门？", when=NOW - timedelta(hours=1))
    pipeline = LeaderboardPipeline(
        llm=_ScriptedClient(),
        conversation_store=conv_store,
        snapshot_store=snap_store,
        clock=lambda: NOW,
    )
    pipeline.compute(window="daily", limit=10)
    snap = snap_store.load("daily")
    titles = {it.representative for it in snap.items}
    assert "图书馆几点关门" in titles
    assert all("手机号" not in t for t in titles)
