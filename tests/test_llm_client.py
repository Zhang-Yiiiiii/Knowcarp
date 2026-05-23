"""LLMClient 单元测试。"""

from pathlib import Path
import sys

import pytest
from pydantic import BaseModel

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.llm.llm_client import (
    FakeLLMClient,
    LLMResponseError,
    OpenAILLMClient,
)


class _PiiResult(BaseModel):
    is_pii: bool
    reason: str = ""


class _TagResult(BaseModel):
    entity: str
    event: str


# ---------- FakeLLMClient ----------


def test_fake_client_matches_by_substring():
    """FakeLLMClient 按 prompt 子串命中返回对应预设。"""

    client = FakeLLMClient(
        {
            "PII": _PiiResult(is_pii=True, reason="contains phone"),
            "标签": _TagResult(entity="图书馆", event="关门时间"),
        }
    )
    pii = client.invoke_json(prompt="请判定 PII：张三 138...", schema=_PiiResult)
    assert pii.is_pii is True
    tag = client.invoke_json(prompt="抽取标签：图书馆几点关门", schema=_TagResult)
    assert tag.entity == "图书馆"


def test_fake_client_records_calls():
    """所有调用会被记录，方便测试断言调用次数。"""

    client = FakeLLMClient(default=_PiiResult(is_pii=False))
    client.invoke_json(prompt="一", schema=_PiiResult)
    client.invoke_json(prompt="二", schema=_PiiResult)
    assert len(client.calls) == 2
    assert client.calls[0]["prompt"] == "一"


def test_fake_client_default_when_no_match():
    """没匹配上时使用 default 兜底。"""

    client = FakeLLMClient(
        {"特殊": _PiiResult(is_pii=True)},
        default=_PiiResult(is_pii=False),
    )
    result = client.invoke_json(prompt="平常的输入", schema=_PiiResult)
    assert result.is_pii is False


def test_fake_client_raises_when_no_match_and_no_default():
    """既无匹配又无 default 应抛 KeyError，避免静默错误。"""

    client = FakeLLMClient({"X": _PiiResult(is_pii=True)})
    with pytest.raises(KeyError):
        client.invoke_json(prompt="不匹配", schema=_PiiResult)


def test_fake_client_schema_mismatch_raises_assertion():
    """预设响应类型与请求 schema 不匹配应抛错，避免测试假阳性。"""

    client = FakeLLMClient({"X": _PiiResult(is_pii=True)})
    with pytest.raises(AssertionError):
        client.invoke_json(prompt="X 测试", schema=_TagResult)


# ---------- OpenAILLMClient（用 stub openai 客户端，不联网） ----------


class _StubMessage:
    def __init__(self, content):
        self.content = content


class _StubChoice:
    def __init__(self, content):
        self.message = _StubMessage(content)


class _StubResponse:
    def __init__(self, content):
        self.choices = [_StubChoice(content)]


class _StubChatCompletions:
    def __init__(self, content):
        self._content = content
        self.last_kwargs = None

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        return _StubResponse(self._content)


class _StubChat:
    def __init__(self, content):
        self.completions = _StubChatCompletions(content)


class _StubOpenAIClient:
    def __init__(self, content):
        self.chat = _StubChat(content)


def _build_client_with_content(content: str) -> OpenAILLMClient:
    return OpenAILLMClient(
        api_key="k",
        base_url="http://example",
        model="m",
        client_factory=lambda api_key, base_url, timeout: _StubOpenAIClient(content),
    )


def test_openai_client_parses_valid_json_into_schema():
    """正常返回的 JSON 应被解析为 schema 实例。"""

    client = _build_client_with_content('{"is_pii": true, "reason": "phone"}')
    result = client.invoke_json(prompt="judge", schema=_PiiResult)
    assert result.is_pii is True
    assert result.reason == "phone"


def test_openai_client_raises_on_invalid_json():
    """非 JSON 内容应抛 LLMResponseError，方便上层降级。"""

    client = _build_client_with_content("not json at all")
    with pytest.raises(LLMResponseError):
        client.invoke_json(prompt="x", schema=_PiiResult)


def test_openai_client_raises_on_schema_mismatch():
    """JSON 字段不满足 schema 应抛 LLMResponseError。"""

    client = _build_client_with_content('{"unrelated": 1}')
    with pytest.raises(LLMResponseError):
        client.invoke_json(prompt="x", schema=_PiiResult)


def test_openai_client_passes_json_mode():
    """请求参数应启用 JSON mode；默认不传 temperature（用模型默认值）。"""

    captured_chat: _StubChat | None = None

    def factory(api_key, base_url, timeout):
        nonlocal captured_chat
        stub = _StubOpenAIClient('{"is_pii": false}')
        captured_chat = stub.chat
        return stub

    client = OpenAILLMClient(
        api_key="k",
        base_url=None,
        model="m",
        client_factory=factory,
    )
    client.invoke_json(prompt="hi", schema=_PiiResult)
    assert captured_chat is not None
    kwargs = captured_chat.completions.last_kwargs
    assert kwargs["response_format"] == {"type": "json_object"}
    assert kwargs["model"] == "m"
    # 默认不传 temperature，避免 gpt-5-nano 这类只接受默认值的模型 400
    assert "temperature" not in kwargs


def test_openai_client_passes_temperature_when_set():
    """显式传 temperature 时应带上该参数。"""

    captured_chat: _StubChat | None = None

    def factory(api_key, base_url, timeout):
        nonlocal captured_chat
        stub = _StubOpenAIClient('{"is_pii": false}')
        captured_chat = stub.chat
        return stub

    client = OpenAILLMClient(
        api_key="k",
        base_url=None,
        model="m",
        temperature=0.5,
        client_factory=factory,
    )
    client.invoke_json(prompt="hi", schema=_PiiResult)
    assert captured_chat is not None
    assert captured_chat.completions.last_kwargs["temperature"] == 0.5
