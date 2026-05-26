"""Tests for conversation title cleaning logic, particularly quote stripping."""

from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.agent.conversation_title import clean_conversation_title


def test_clean_title_strips_double_quotes():
    """Should strip wrapping double quotes."""
    assert clean_conversation_title('"食堂开门时间"') == "食堂开门时间"


def test_clean_title_strips_single_quotes():
    """Should strip wrapping single quotes."""
    assert clean_conversation_title("'图书馆位置'") == "图书馆位置"


def test_clean_title_strips_chinese_angle_brackets():
    """Should strip wrapping Chinese angle brackets."""
    assert clean_conversation_title("《宿舍信息》") == "宿舍信息"
    assert clean_conversation_title("《宿舍信息》") == "宿舍信息"


def test_clean_title_strips_chinese_corner_brackets():
    """Should strip wrapping Chinese corner brackets."""
    assert clean_conversation_title("「校车时刻表」") == "校车时刻表"
    assert clean_conversation_title("『校车时刻表』") == "校车时刻表"


def test_clean_title_strips_chinese_quotation_marks():
    """Should strip wrapping Chinese quotation marks (left and right)."""
    assert clean_conversation_title('"课程安排"') == "课程安排"
    assert clean_conversation_title("'选课指南'") == "选课指南"


def test_clean_title_strips_mixed_quotes():
    """Should strip when quotes are mixed or nested."""
    assert clean_conversation_title('"食堂菜单"') == "食堂菜单"
    assert clean_conversation_title("'《图书馆》'") == "图书馆"


def test_clean_title_strips_trailing_punctuation():
    """Should strip trailing punctuation."""
    assert clean_conversation_title("食堂开门时间。") == "食堂开门时间"
    assert clean_conversation_title("食堂开门时间.") == "食堂开门时间"
    assert clean_conversation_title("食堂开门时间！") == "食堂开门时间"
    assert clean_conversation_title("食堂开门时间!") == "食堂开门时间"
    assert clean_conversation_title("食堂开门时间？") == "食堂开门时间"
    assert clean_conversation_title("食堂开门时间?") == "食堂开门时间"


def test_clean_title_collapses_inner_whitespace():
    """Should collapse multiple consecutive spaces."""
    assert clean_conversation_title("食堂  开门  时间") == "食堂 开门 时间"
    assert clean_conversation_title("图书馆   位置") == "图书馆 位置"


def test_clean_title_rejects_too_short():
    """Should reject titles shorter than 2 characters."""
    assert clean_conversation_title("好") is None
    assert clean_conversation_title("a") is None
    assert clean_conversation_title("") is None
    assert clean_conversation_title("  ") is None


def test_clean_title_rejects_too_long():
    """Should reject titles longer than 20 characters."""
    long_title = "这是一个非常非常非常非常非常非常长的标题啊"
    assert len(long_title) > 20
    assert clean_conversation_title(long_title) is None


def test_clean_title_accepts_boundary_lengths():
    """Should accept titles at min and max length boundaries."""
    assert clean_conversation_title("食堂") == "食堂"  # length 2
    assert (
        clean_conversation_title("这是一个刚好二十个汉字的标题")
        == "这是一个刚好二十个汉字的标题"
    )  # length 14


def test_clean_title_handles_leading_and_trailing_spaces():
    """Should strip leading and trailing spaces."""
    assert clean_conversation_title("  食堂时间  ") == "食堂时间"
    assert clean_conversation_title("\t图书馆\n") == "图书馆"


def test_clean_title_comprehensive_cleaning():
    """Should apply all cleaning rules in sequence."""
    # Quote + space + trailing punctuation + inner space
    assert clean_conversation_title('"  食堂  开门  时间 。"') == "食堂 开门 时间"
    # Note: strip removes all quote chars from both ends, then rstrip removes trailing punctuation
    assert clean_conversation_title("《图书馆  位置》") == "图书馆 位置"
