"""验证 grounding evaluator 的前置过滤：无效输入不应触发发帖建议。"""

from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.rag.grounding import GroundingEvaluator, _CHAT_ONLY_PATTERN


class _ExplodingChatModel:
    """LLM 被调用则测试失败——前置过滤应拦住这些 case。"""

    def invoke(self, messages):
        raise AssertionError("LLM should NOT be called for filtered input.")


# === 测试数据 ===

# 应该被前置过滤拦截（不触发发帖，也不调 LLM）
SHOULD_BLOCK = [
    # 纯问候
    "你好",
    "您好",
    "hi",
    "hello",
    "嗨",
    "在吗",
    "有人吗",
    # 太短
    "嗯",
    "哦",
    "？",
    # 寒暄/感谢
    "谢谢",
    "好的",
    "知道了",
    "明白了",
    "收到",
    "ok",
    # 问候时间
    "早安",
    "晚安",
    "早上好",
    "下午好",
    # 告别
    "拜拜",
    "再见",
    "bye",
    # 纯情绪
    "哈哈哈哈",
    "呵呵",
    "嘻嘻嘻",
    # 辱骂
    "垃圾",
    "废物",
    "sb",
    "傻逼",
    "fuck",
    # 测试输入
    "测试",
    "test",
    "asdfasdf",
    "12345",
    # 评价系统
    "你真厉害",
    "你好聪明",
    "你是谁",
    "你叫什么",
    "你能做什么",
    # 重复字符
    "啊啊啊啊啊",
    "哈哈哈哈哈哈",
    # 纯标点
    "？？？",
    "！！！",
    "......",
    # 带称呼的问候
    "你好啊",
    "hello！",
    "hi~",
]

# 应该通过前置过滤（真正的校园问题，需要走 LLM 判断）
SHOULD_PASS = [
    "图书馆几点关门",
    "今年体测什么时候",
    "宿舍门禁是几点",
    "食堂有什么好吃的",
    "选课系统怎么用",
    "体育馆游泳要预约吗",
    "奖学金怎么申请",
    "校巴最晚几点",
    "快递站在哪里",
    "社团招新什么时候开始",
    "华工附近有什么好餐厅",
    "毕业论文格式要求是什么",
    "计算机学院办公室在哪",
    "校医院看病要带什么",
    "学校wifi密码是多少",
]


class TestPostworthyFilter:
    """测试 _is_postworthy 方法的规则过滤。"""

    @pytest.mark.parametrize("question", SHOULD_BLOCK)
    def test_blocks_invalid_input(self, question: str) -> None:
        assert GroundingEvaluator._is_postworthy(question) is False, (
            f"应该被过滤但未被过滤: {question!r}"
        )

    @pytest.mark.parametrize("question", SHOULD_PASS)
    def test_passes_valid_campus_questions(self, question: str) -> None:
        assert GroundingEvaluator._is_postworthy(question) is True, (
            f"正常校园问题被误过滤: {question!r}"
        )


class TestEvaluateShortCircuit:
    """验证 evaluate 对无效输入直接返回 answer_found=True，不调 LLM。"""

    @pytest.mark.parametrize("question", SHOULD_BLOCK)
    def test_no_llm_call_for_blocked(self, question: str) -> None:
        evaluator = GroundingEvaluator(chat_model=_ExplodingChatModel())
        result = evaluator.evaluate(question, [])

        assert result.answer_found is True
        assert result.contribution_suggestion is None
