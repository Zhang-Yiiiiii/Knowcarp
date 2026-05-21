"""Tests for the recommendation text encoder.

避免实测加载 bge（慢、占内存）；用 monkeypatch 替换底层加载函数。
真实 bge 的加载留给后续单独的可选慢测，本文件不触发。
"""

from pathlib import Path
import sys

import numpy as np
import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

import app.reco.encoder as encoder_module
from app.reco.encoder import BaseTextEncoder, BgeTextEncoder


class _FakeSentenceTransformer:
    """测试用的最小 SentenceTransformer 替身。"""

    instantiation_count = 0

    def __init__(self, path: str) -> None:
        type(self).instantiation_count += 1
        self.path = path
        self._dim = 8

    def encode(self, texts):
        return np.zeros((len(texts), self._dim))

    def get_sentence_embedding_dimension(self) -> int:
        return self._dim


@pytest.fixture
def fake_loader(monkeypatch):
    """把 encoder._load_sentence_transformer 替换为 fake 加载函数。"""

    _FakeSentenceTransformer.instantiation_count = 0
    monkeypatch.setattr(
        encoder_module,
        "_load_sentence_transformer",
        lambda path: _FakeSentenceTransformer(path),
    )
    return _FakeSentenceTransformer


# ---------- BaseTextEncoder ----------


def test_base_text_encoder_is_abstract() -> None:
    """BaseTextEncoder 是抽象类，不能直接实例化。"""

    with pytest.raises(TypeError):
        BaseTextEncoder()  # type: ignore[abstract]


# ---------- BgeTextEncoder ----------


def test_bge_encoder_defaults_to_settings_path() -> None:
    """未指定路径时使用 settings.embedding_model。"""

    from app.config import settings

    encoder = BgeTextEncoder()
    assert encoder.model_path == settings.embedding_model


def test_bge_encoder_accepts_explicit_path() -> None:
    """显式传入的路径优先于默认。"""

    encoder = BgeTextEncoder(model_path="/custom/path")
    assert encoder.model_path == "/custom/path"


def test_bge_encoder_does_not_load_at_construction(fake_loader) -> None:
    """实例化时不加载模型（惰性加载）。"""

    BgeTextEncoder(model_path="/whatever")
    assert fake_loader.instantiation_count == 0


def test_bge_encoder_lazy_loads_once_on_encode(fake_loader) -> None:
    """首次 encode 触发加载，后续 encode 复用已加载的模型。"""

    encoder = BgeTextEncoder(model_path="/whatever")
    vectors_a = encoder.encode(["hello", "world"])
    vectors_b = encoder.encode(["again"])

    assert fake_loader.instantiation_count == 1
    assert vectors_a.shape == (2, 8)
    assert vectors_b.shape == (1, 8)
    assert vectors_a.dtype == np.float32


def test_bge_encoder_dimension_triggers_load(fake_loader) -> None:
    """dimension 属性会触发加载并返回模型维度。"""

    encoder = BgeTextEncoder(model_path="/whatever")
    assert encoder.dimension == 8
    assert fake_loader.instantiation_count == 1
