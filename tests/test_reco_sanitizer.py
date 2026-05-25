"""输入清洗与垃圾判定单测。"""

from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.sanitizer import (
    REASON_GREETING,
    REASON_NO_MEANING,
    REASON_REPEATED,
    REASON_TEST_INPUT,
    REASON_TOO_SHORT,
    sanitize,
)


# ---------- 接受路径（正常问题应原样通过或仅去噪） ----------


def test_normal_question_accepted_unchanged():
    """干净的问题原样通过。"""

    r = sanitize("图书馆几点关门？")
    assert r.accepted is True
    assert r.cleaned == "图书馆几点关门？"
    assert r.reason == ""


def test_strips_greeting_prefix():
    """前缀问候被剥离，主体保留。"""

    r = sanitize("亲爱的小鲤~~~图书馆什么时候关门哇？")
    assert r.accepted is True
    assert "亲爱" not in r.cleaned
    assert "图书馆" in r.cleaned
    assert "关门" in r.cleaned


def test_strips_please_prefix():
    """请问 / 麻烦 类前缀被剥离。"""

    r = sanitize("请问 食堂几点关？")
    assert r.accepted is True
    assert r.cleaned.startswith("食堂")


def test_collapses_repeated_punctuation():
    """连续重复标点合并为一个。"""

    r = sanitize("图书馆几点关门???")
    assert r.accepted is True
    assert r.cleaned.endswith("?")
    assert "??" not in r.cleaned


def test_strips_trailing_modal_particles():
    """句末语气词被剥离，问号保留。"""

    r = sanitize("食堂几点关门哇？")
    assert r.accepted is True
    assert "哇" not in r.cleaned
    assert r.cleaned.endswith("？")


def test_typo_still_accepted():
    """错别字（图书管/图书馆）不应被过滤——内容有效。"""

    r = sanitize("图书管的关门时间")
    assert r.accepted is True


# ---------- 拒绝路径 ----------


@pytest.mark.parametrize("text", ["你好", "在吗", "有人吗", "hello", "Hi", "嗯嗯"])
def test_greeting_only_rejected(text):
    """纯问候/寒暄被拒绝。"""

    r = sanitize(text)
    assert r.accepted is False
    # 太短或问候，两类原因都可接受
    assert r.reason in {REASON_GREETING, REASON_TOO_SHORT}


@pytest.mark.parametrize("text", ["测试", "test", "试试", "asdfasdf", "12345"])
def test_test_input_rejected(text):
    """测试性输入被拒绝。"""

    r = sanitize(text)
    assert r.accepted is False
    assert r.reason in {REASON_TEST_INPUT, REASON_TOO_SHORT}


def test_too_short_rejected():
    """长度不足的输入被拒绝。"""

    r = sanitize("食堂")  # 2 字
    assert r.accepted is False
    assert r.reason == REASON_TOO_SHORT


def test_pure_repeated_char_rejected():
    """纯重复字符（aaaa / 哈哈哈哈）被拒绝。"""

    assert sanitize("aaaaaa").accepted is False
    assert sanitize("哈哈哈哈哈哈").accepted is False


def test_pure_punctuation_rejected():
    """纯标点 / 无中英文数字内容被拒绝（合并后可能短到 too_short）。"""

    r = sanitize("？？？！！！。。。")
    assert r.accepted is False
    assert r.reason in {REASON_NO_MEANING, REASON_REPEATED, REASON_TOO_SHORT}


def test_empty_or_whitespace_rejected():
    """空字符串或纯空白被拒绝。"""

    assert sanitize("").accepted is False
    assert sanitize("   \t  ").accepted is False


# ---------- 鲁棒性 ----------


def test_none_treated_as_empty():
    """sanitize(None) 不应崩溃，等价于空字符串。"""

    r = sanitize(None)  # type: ignore[arg-type]
    assert r.accepted is False


def test_long_real_question_still_accepted():
    """口语化前后缀都剥离后，长问题仍被接受。"""

    r = sanitize("您好~~~请问图书馆借书一次最多能借几本啊呢？？？")
    assert r.accepted is True
    assert "图书馆" in r.cleaned
    assert "借" in r.cleaned
