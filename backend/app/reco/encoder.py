"""推荐侧文本编码器封装。

设计见 docs/recommendation-design.md §4.2 / §7.1 / §11(🔴-1 修正):
推荐侧**独立封装** sentence-transformers,不依赖 llama-index;仅复用
``settings.embedding_model`` 这个模型名常量,保证用户塔 / 物品塔 / RAG
三方编码器版本一致、向量空间可比。

bge 模型采用**惰性加载**:实例化 BgeTextEncoder 不触发加载,首次
encode / dimension 访问时才加载,加载一次后复用。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any

import numpy as np

from app.config import settings


class BaseTextEncoder(ABC):
    """文本编码器抽象基类。"""

    @abstractmethod
    def encode(self, texts: Sequence[str]) -> np.ndarray:
        """把一批文本编码为 ``(n_texts, dimension)`` 的浮点数组。"""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """编码向量的维度。"""


def _load_sentence_transformer(model_path: str) -> Any:
    """加载 sentence-transformers 模型(独立函数,便于测试时替换)。"""

    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_path)


class BgeTextEncoder(BaseTextEncoder):
    """基于 sentence-transformers 的 bge-small-zh 文本编码器(冻结使用)。"""

    def __init__(self, model_path: str | None = None) -> None:
        """记录模型路径,**不立即加载模型**(惰性加载)。

        Args:
            model_path: bge 模型本地路径或名称;为 ``None`` 时使用
                ``settings.embedding_model``(后端与推荐共用同一常量,
                保证向量空间一致)。
        """

        self._model_path = model_path or settings.embedding_model
        self._model: Any | None = None
        self._dimension: int | None = None

    @property
    def model_path(self) -> str:
        """返回当前使用的模型路径(用于诊断 / 排查)。"""

        return self._model_path

    @property
    def dimension(self) -> int:
        """返回编码向量维度,首次访问时触发加载。"""

        self._ensure_loaded()
        assert self._dimension is not None
        return self._dimension

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        """编码一批文本,首次调用时加载模型。"""

        self._ensure_loaded()
        assert self._model is not None
        result = self._model.encode(list(texts))
        return np.asarray(result, dtype=np.float32)

    def _ensure_loaded(self) -> None:
        """惰性加载模型,只加载一次。"""

        if self._model is not None:
            return
        self._model = _load_sentence_transformer(self._model_path)
        self._dimension = int(self._model.get_sentence_embedding_dimension())
