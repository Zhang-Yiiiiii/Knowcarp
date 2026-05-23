"""pipeline 接入动态词库的集成测试：本批内标签一致 + 跨次稳定。"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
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
from app.reco.tag_vocabulary import TagVocabularyStore
from app.reco.title import TitleResult

NOW = datetime(2026, 5, 23, 12, 0, 0, tzinfo=timezone.utc)


def _extract_user_text(prompt: str) -> str:
    matches = re.findall(r"<text>\s*(.*?)\s*</text>", prompt, re.DOTALL)
    return matches[-1] if matches else ""


class _VocabAwareClient(LLMClient):
    """模拟一个「会犯措辞抖动」的 LLM：

    - 对图书馆关门类问题，若 prompt 里**没给候选**，按问题措辞返回不同 event
      （"关门时间" / "闭馆"），模拟 temperature 抖动；
    - 若 prompt 里**给了候选**且候选含 (图书馆,关门时间)，则乖乖挑它。

    用来验证：词库候选注入后，抖动被消除。
    """

    def invoke_json(self, *, prompt, schema):
        name = schema.__name__
        if name == "PiiJudgment":
            return PiiJudgment(is_pii=False)
        if name == "TagJudgment":
            text = _extract_user_text(prompt)
            has_candidates = "已知标签" in prompt and "图书馆, 关门时间" in prompt
            if "关门" in text or "闭馆" in text:
                if has_candidates:
                    return TagJudgment(entity="图书馆", event="关门时间")
                # 没候选时按措辞抖动
                if "闭馆" in text:
                    return TagJudgment(entity="图书馆", event="闭馆")
                return TagJudgment(entity="图书馆", event="关门时间")
            return TagJudgment(entity="通用", event="其它")
        if name == "TitleResult":
            return TitleResult(title="图书馆几点关门", source="selected")
        raise AssertionError(name)


@pytest.fixture
def env(tmp_path):
    cfg = global_settings.model_copy(
        update={"app_sqlite_path": tmp_path / "app.sqlite3"}
    )
    return (
        ConversationStore(config=cfg),
        SnapshotStore(config=cfg),
        TagVocabularyStore(config=cfg),
    )


def _save(store, *, conv, content, when, user="u"):
    store.save_turn(
        conversation_id=conv, user_id=user, knowledge_base_id="kb",
        user_message_id=f"m-{conv}-u", user_content=content,
        user_created_at=when,
        assistant_message_id=f"m-{conv}-a", assistant_content="x",
        assistant_created_at=when + timedelta(seconds=1),
        mode="rag+llm", sources=[],
    )


def test_vocab_merges_what_free_tagging_would_split(env):
    """带词库时，"几点关门"和"什么时候闭馆"被归到同一标签（种子里有 关门时间）。"""

    conv_store, snap_store, vocab = env
    _save(conv_store, conv="c1", content="图书馆几点关门？", when=NOW - timedelta(hours=1), user="a")
    _save(conv_store, conv="c2", content="图书馆什么时候闭馆", when=NOW - timedelta(hours=1), user="b")

    pipeline = LeaderboardPipeline(
        llm=_VocabAwareClient(),
        conversation_store=conv_store,
        snapshot_store=snap_store,
        vocabulary_store=vocab,
        clock=lambda: NOW,
    )
    pipeline.compute(window="daily", limit=10)
    snap = snap_store.load("daily")
    # 两条不同措辞合并成一条 count=2（种子词库 (图书馆,关门时间) 把闭馆吸过去）
    assert len(snap.items) == 1
    assert snap.items[0].count == 2


def test_new_topic_added_to_vocabulary(env):
    """词库里没有的新话题会被新建并写回词库。"""

    conv_store, snap_store, vocab = env
    # "失物招领" 不在种子里
    _save(conv_store, conv="c1", content="失物招领处在哪里啊啊", when=NOW - timedelta(hours=1), user="a")

    class _NewTopicClient(LLMClient):
        def invoke_json(self, *, prompt, schema):
            if schema.__name__ == "PiiJudgment":
                return PiiJudgment(is_pii=False)
            if schema.__name__ == "TagJudgment":
                return TagJudgment(entity="失物招领", event="地点")
            return TitleResult(title="失物招领处在哪", source="selected")

    pipeline = LeaderboardPipeline(
        llm=_NewTopicClient(),
        conversation_store=conv_store,
        snapshot_store=snap_store,
        vocabulary_store=vocab,
        clock=lambda: NOW,
    )
    pipeline.compute(window="daily", limit=10)
    # 新标签进库
    assert ("失物招领", "地点") in vocab.load_all()


def test_pipeline_without_vocab_still_works(env):
    """不注入词库时退回自由生成，pipeline 仍正常（向后兼容）。"""

    conv_store, snap_store, _ = env
    _save(conv_store, conv="c1", content="图书馆几点关门？", when=NOW - timedelta(hours=1), user="a")

    pipeline = LeaderboardPipeline(
        llm=_VocabAwareClient(),
        conversation_store=conv_store,
        snapshot_store=snap_store,
        vocabulary_store=None,
        clock=lambda: NOW,
    )
    metrics = pipeline.compute(window="daily", limit=10)
    assert metrics.items_count == 1
