"""Tests for LlamaIndex embedding configuration."""

from pathlib import Path
import sys
from types import SimpleNamespace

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


class _FakeStorageContext:
    """Minimal storage context double used by load-index tests."""

    def __init__(self, persist_dir: str) -> None:
        self.persist_dir = persist_dir


class _FakePersistedIndex:
    """Minimal vector index double used by build-index tests."""

    def __init__(self) -> None:
        self.persist_calls: list[str] = []
        self.storage_context = SimpleNamespace(persist=self.persist)

    def persist(self, persist_dir: str) -> None:
        self.persist_calls.append(persist_dir)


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


def test_load_index_reuses_cached_index(monkeypatch, tmp_path) -> None:
    """同一进程内重复读取索引时复用已加载的内存对象。"""

    index_dir = tmp_path / "index"
    index_dir.mkdir()
    (index_dir / "docstore.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        index_service_module,
        "settings",
        SimpleNamespace(index_dir=index_dir),
    )

    service = IndexService()
    monkeypatch.setattr(service, "configure", lambda: None)
    monkeypatch.setattr(
        index_service_module,
        "StorageContext",
        SimpleNamespace(
            from_defaults=lambda persist_dir: _FakeStorageContext(persist_dir)
        ),
    )

    loaded_contexts: list[str] = []
    fake_index = object()

    def _fake_load_index_from_storage(storage_context) -> object:
        loaded_contexts.append(storage_context.persist_dir)
        return fake_index

    monkeypatch.setattr(
        index_service_module,
        "load_index_from_storage",
        _fake_load_index_from_storage,
    )

    first_index = service.load_index()
    second_index = service.load_index()

    assert first_index is fake_index
    assert second_index is fake_index
    assert loaded_contexts == [str(index_dir)]


def test_build_index_updates_in_memory_cache(monkeypatch, tmp_path) -> None:
    """重建索引后更新进程内缓存，后续读取无需再次走磁盘加载。"""

    index_dir = tmp_path / "index"
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    monkeypatch.setattr(
        index_service_module,
        "settings",
        SimpleNamespace(
            index_dir=index_dir,
            collection_name="campus_knowledge",
        ),
    )
    monkeypatch.setattr(index_service_module, "load_documents", lambda _: [object()])

    fake_index = _FakePersistedIndex()
    monkeypatch.setattr(
        index_service_module,
        "VectorStoreIndex",
        SimpleNamespace(from_documents=lambda documents, show_progress: fake_index),
    )

    service = IndexService()
    service._cached_index = object()
    monkeypatch.setattr(service, "configure", lambda: None)
    monkeypatch.setattr(
        index_service_module,
        "load_index_from_storage",
        lambda _: (_ for _ in ()).throw(
            AssertionError("load_index should reuse the freshly built cache")
        ),
    )

    response = service.build_index_from_directory(raw_dir)

    assert response.collection_name == "campus_knowledge"
    assert fake_index.persist_calls == [str(index_dir)]
    assert service.load_index() is fake_index


class _FakeInsertableIndex:
    """记录 insert / persist 的索引替身。"""

    def __init__(self) -> None:
        self.inserted: list[object] = []
        self.persist_calls: list[str] = []
        self.storage_context = SimpleNamespace(persist=self._persist)

    def insert(self, document: object) -> None:
        self.inserted.append(document)

    def _persist(self, persist_dir: str) -> None:
        self.persist_calls.append(persist_dir)


def test_insert_knowledge_entry_inserts_and_persists(monkeypatch, tmp_path) -> None:
    """有索引时，approved 条目被转成 Document 插入并持久化。"""

    index_dir = tmp_path / "index"
    index_dir.mkdir()
    (index_dir / "docstore.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        index_service_module, "settings", SimpleNamespace(index_dir=index_dir)
    )

    fake_index = _FakeInsertableIndex()
    service = IndexService()
    service._cached_index = fake_index
    monkeypatch.setattr(service, "configure", lambda: None)

    inserted = service.insert_knowledge_entry(
        entry_id="e1",
        question="体测时间",
        answer="第 12 周",
        keywords=["体测"],
        source="post_review",
    )

    assert inserted is True
    assert len(fake_index.inserted) == 1
    doc = fake_index.inserted[0]
    assert "体测时间" in doc.text and "第 12 周" in doc.text
    assert doc.metadata["entry_id"] == "e1"
    assert doc.metadata["source"] == "post_review"
    assert fake_index.persist_calls == [str(index_dir)]


def test_insert_knowledge_entry_skips_when_no_index(monkeypatch, tmp_path) -> None:
    """索引尚未构建时返回 False、不报错（留待下次 build 合并）。"""

    monkeypatch.setattr(
        index_service_module,
        "settings",
        SimpleNamespace(index_dir=tmp_path / "missing-index"),
    )
    service = IndexService()

    inserted = service.insert_knowledge_entry(
        entry_id="e1", question="Q", answer="A"
    )

    assert inserted is False
