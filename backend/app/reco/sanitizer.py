"""排行榜流水线的输入清洗与垃圾判定（纯规则、零 LLM 调用）。

职责：
- **清洗**：去掉前后问候/语气词、合并重复标点、修剪空白。保留主体含义。
- **判定**：太短 / 纯重复字符 / 纯问候 / 纯标点 → 标记 ``accepted=False``。

下游 PII 判定与标签抽取只处理 ``accepted=True`` 的条目，节省 LLM 调用。
不做 prompt-injection 转义：那是 prompt 模板层的事；sanitizer 只关心
噪声与垃圾。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# 中文/英文常见问候、寒暄前缀；命中后被剥离
_PREFIX_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p)
    for p in (
        # 称呼语 + 短姓名/昵称 + 必须的分隔符（~ / 空白 / 标点）
        # 强制分隔符避免贪婪吞掉主体（如"亲爱的小鲤~~~图书馆..."不要吞图书馆）
        r"^(亲爱的|尊敬的)[^，,。？?！!~～\s]{0,5}[，,~～\s]+",
        r"^(你好|您好|hello|hi|嗨|哈喽)[啊呀哇呢嘛嘞~～\s，,]*",
        r"^(请问|想问|问一下|问下|麻烦|打扰一下)[\s，,]*",
        r"^(那个|那啥|emm+|呃+|额+|嗯+)[\s，,]*",
    )
)

# 句末多余语气词（保留句号问号本身，仅剥离纯语气尾巴）
_SUFFIX_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p)
    for p in (
        r"[~～]+$",
        r"[啊呀哇呢嘛嘞嗷哎噢哦呐喔](?=[？?！!。\s]*$)",
    )
)

# 纯问候/寒暄（清洗后只剩这些就视作垃圾）
_GREETING_ONLY_PATTERN = re.compile(
    r"^(在吗|在不在|有人吗|hello+|hi+|嗨+|哈喽+|你好|您好|嗯+|哦+|哈+|呵+)[\s？?！!。]*$",
    re.IGNORECASE,
)

# 测试性输入：覆盖 "测试/test/试试"、键盘连击（asdf / qwer / zxcv 的重复）、纯数字串
_TEST_INPUT_PATTERN = re.compile(
    r"^("
    r"测试|test+|试试|"
    r"(asdf)+|(qwer)+|(zxcv)+|(1234)+|"
    r"\d{3,}"
    r")[\s？?！!。]*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SanitizeResult:
    """一条输入清洗与判定的结果。

    Attributes:
        accepted: 是否进入下游流水线。
        cleaned: 清洗后的文本（去掉问候/语气尾词、压缩重复标点）；
            当 ``accepted=False`` 时仍保留以便调试。
        reason: 拒绝原因（accepted=True 时为空串）。可选值见模块常量
            ``REASON_*``。
    """

    accepted: bool
    cleaned: str
    reason: str


REASON_TOO_SHORT = "too_short"
REASON_REPEATED = "repeated"
REASON_GREETING = "greeting"
REASON_TEST_INPUT = "test_input"
REASON_NO_MEANING = "no_meaning"

MIN_LENGTH = 4  # 字符数；含中文标点。短于此一律 reject


def sanitize(text: str) -> SanitizeResult:
    """清洗并判定一条文本是否值得进入排行榜流水线。

    清洗步骤：strip → 剥离前缀问候 → 剥离尾部语气词 → 合并重复标点 →
    再次 strip。判定基于清洗后的结果。
    """

    cleaned = (text or "").strip()
    for pattern in _PREFIX_PATTERNS:
        cleaned = pattern.sub("", cleaned, count=1)
    for pattern in _SUFFIX_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    # 合并连续重复的标点（??? → ?；~~~~ → ~）
    cleaned = re.sub(r"([？?！!。，,~～])\1+", r"\1", cleaned)
    cleaned = cleaned.strip()

    if len(cleaned) < MIN_LENGTH:
        return SanitizeResult(False, cleaned, REASON_TOO_SHORT)

    if _GREETING_ONLY_PATTERN.match(cleaned):
        return SanitizeResult(False, cleaned, REASON_GREETING)

    if _TEST_INPUT_PATTERN.match(cleaned):
        return SanitizeResult(False, cleaned, REASON_TEST_INPUT)

    # 纯重复字符（如 "aaaaaa" "哈哈哈哈哈"）
    distinct_chars = {c for c in cleaned if not c.isspace()}
    if len(distinct_chars) <= 2 and len(cleaned) >= 3:
        return SanitizeResult(False, cleaned, REASON_REPEATED)

    # 纯标点 / 无中英文数字
    has_meaningful = re.search(r"[一-鿿A-Za-z0-9]", cleaned)
    if not has_meaningful:
        return SanitizeResult(False, cleaned, REASON_NO_MEANING)

    return SanitizeResult(True, cleaned, "")
