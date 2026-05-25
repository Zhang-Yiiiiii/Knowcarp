"""统一的 JSON LLM 客户端接口。

排行榜流水线的所有 LLM 调用（PII 判定 / 标签抽取 / 簇标题）都通过
LLMClient 这一个接口走，便于：

- 单测用 FakeLLMClient 注入确定性响应，不联网；
- 未来加缓存 / 限流 / 重试时，包一个装饰器即可，业务代码不动。

MVP 实现 :class:`OpenAILLMClient` 直接调 OpenAI 兼容 endpoint，
走 ``response_format={"type": "json_object"}`` 强制 JSON 输出，
再用 Pydantic schema 验证。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Type, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class LLMResponseError(RuntimeError):
    """LLM 返回内容无法解析为目标 schema 时抛出。"""


class LLMClient(ABC):
    """所有 LLM JSON 调用的统一接口。"""

    @abstractmethod
    def invoke_json(self, *, prompt: str, schema: Type[T]) -> T:
        """调 LLM 并把返回内容解析为 ``schema`` 的 Pydantic 实例。

        Raises:
            LLMResponseError: 返回非合法 JSON 或不满足 schema。
            其余底层异常（网络 / 鉴权）由实现按需透传，便于上层降级。
        """


class OpenAILLMClient(LLMClient):
    """直连 OpenAI 兼容 endpoint 的实现（生产路径）。

    所有可调参数注入到构造函数，便于测试中替换 fake openai client。
    """

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str | None,
        model: str,
        timeout: float = 30.0,
        temperature: float | None = None,
        client_factory=None,
    ) -> None:
        """初始化客户端。

        Args:
            api_key: OpenAI 兼容 endpoint 的 API key。
            base_url: 自定义 endpoint（如 hash070 代理）；None 走官方。
            model: 模型名（如 ``gpt-5-nano-2025-08-07``）。
            timeout: 单次请求超时（秒）。
            temperature: 采样温度；``None`` 表示**不传**该参数，用模型默认值。
                注意：部分新模型（如 gpt-5-nano）只接受默认 temperature=1，
                传 0 会 400 报错，所以默认 None 最安全。
            client_factory: 测试可注入 ``(api_key, base_url, timeout) -> client``；
                生产留空时用真实 openai.OpenAI。
        """

        if client_factory is None:
            from openai import OpenAI

            def _default_factory(api_key, base_url, timeout):
                kwargs = {"api_key": api_key, "timeout": timeout}
                if base_url:
                    kwargs["base_url"] = base_url
                return OpenAI(**kwargs)

            client_factory = _default_factory

        self._client = client_factory(api_key, base_url, timeout)
        self._model = model
        self._temperature = temperature

    def invoke_json(self, *, prompt: str, schema: Type[T]) -> T:
        """以 JSON mode 调一次 LLM，校验并返回 ``schema`` 实例。"""

        kwargs = {
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
        }
        if self._temperature is not None:
            kwargs["temperature"] = self._temperature

        response = self._client.chat.completions.create(**kwargs)
        raw = response.choices[0].message.content or ""
        try:
            return schema.model_validate_json(raw)
        except ValidationError as exc:
            raise LLMResponseError(
                f"LLM 返回不满足 {schema.__name__} 的 schema：{raw[:200]}"
            ) from exc


class FakeLLMClient(LLMClient):
    """测试用：按 prompt 子串匹配返回预设响应。

    用法::

        client = FakeLLMClient({
            "PII": PiiResult(is_pii=True),
            "标签": TagResult(entity="图书馆", event="关门时间"),
        })
        client.invoke_json(prompt="...判定 PII...", schema=PiiResult)
        # 命中包含 'PII' 的 key

    单一 fallback 用 ``default``::

        FakeLLMClient(default=PiiResult(is_pii=False))
    """

    def __init__(
        self,
        responses: dict[str, BaseModel] | None = None,
        *,
        default: BaseModel | None = None,
    ) -> None:
        self._responses = responses or {}
        self._default = default
        self.calls: list[dict] = []

    def invoke_json(self, *, prompt: str, schema: Type[T]) -> T:
        self.calls.append({"prompt": prompt, "schema": schema.__name__})
        for key, response in self._responses.items():
            if key in prompt:
                if not isinstance(response, schema):
                    raise AssertionError(
                        f"FakeLLMClient: '{key}' 对应响应类型 "
                        f"{type(response).__name__} 与请求 schema "
                        f"{schema.__name__} 不匹配"
                    )
                return response
        if self._default is not None:
            if not isinstance(self._default, schema):
                raise AssertionError(
                    f"FakeLLMClient default 类型 {type(self._default).__name__} "
                    f"与请求 schema {schema.__name__} 不匹配"
                )
            return self._default
        raise KeyError(
            f"FakeLLMClient：没有匹配的预设响应。prompt 前 80 字：{prompt[:80]}"
        )
