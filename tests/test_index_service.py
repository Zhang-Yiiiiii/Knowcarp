"""Tests for LlamaIndex embedding configuration."""

from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

import app.services.index_service as index_service_module
from app.config import ROOT_DIR, Settings
from app.services.index_service import IndexService


class _FakeEmbedding:
    """记录初始化参数的 HuggingFaceEmbedding 替身。"""

    created_model_names: list[str] = []

    def __init__(self, model_name: str) -> None:
        type(self).created_model_names.append(model_name)


class _FakeLlamaSettings:
    """避免测试触发 LlamaIndex 对真实 embedding 基类的校验。"""

    embed_model = None
    node_parser = None


def test_settings_prefer_local_embedding_model_path(monkeypatch, tmp_path) -> None:
    """EMBEDDING_MODEL_PATH 存在时优先使用本地模型目录。"""

    local_model = tmp_path / "bge"
    local_model.mkdir()
    monkeypatch.setenv("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")
    monkeypatch.setenv("EMBEDDING_MODEL_PATH", str(local_model))

    config = Settings(_env_file=None)

    assert config.embedding_model_source == str(local_model)


def test_settings_resolve_relative_embedding_model_path_from_project_root() -> None:
    """相对模型路径按项目根目录解析，避免依赖命令执行目录。"""

    config = Settings(_env_file=None, EMBEDDING_MODEL_PATH="models/bge")

    assert config.embedding_model_source == str(ROOT_DIR / "models" / "bge")


def test_index_service_uses_configured_embedding_model_source(
    monkeypatch, tmp_path
) -> None:
    """IndexService 初始化 embedding 时使用解析后的模型来源。"""

    local_model = tmp_path / "bge"
    local_model.mkdir()
    config = Settings(_env_file=None, EMBEDDING_MODEL_PATH=str(local_model))
    _FakeEmbedding.created_model_names = []
    monkeypatch.setattr(index_service_module, "settings", config)
    monkeypatch.setattr(index_service_module, "HuggingFaceEmbedding", _FakeEmbedding)
    monkeypatch.setattr(index_service_module, "LlamaSettings", _FakeLlamaSettings)

    IndexService().configure()

    assert _FakeEmbedding.created_model_names == [str(local_model)]


def test_index_service_rejects_missing_local_embedding_model(monkeypatch) -> None:
    """本地模型路径缺失时抛出面向用户的配置错误。"""

    missing_model = "/tmp/knowcarp-missing-bge-model"
    config = Settings(_env_file=None, EMBEDDING_MODEL_PATH=missing_model)
    monkeypatch.setattr(index_service_module, "settings", config)

    with pytest.raises(RuntimeError, match="EMBEDDING_MODEL_PATH"):
        IndexService().configure()
