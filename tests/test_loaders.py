"""Tests for structured loader normalization."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.ingest.loader_strategy import CsvFaqLoaderStrategy
from app.ingest.loader_strategy import FaqJsonLoaderStrategy
from app.ingest.loader_strategy import NormalizedJsonLoaderStrategy
from app.ingest.loader_strategy import RawFileLoaderStrategy
from app.ingest.loader_strategies import build_default_loader_registry
from app.ingest.loaders import load_documents


def test_load_documents_keeps_faq_json_support(tmp_path: Path) -> None:
    """Load FAQ JSON rows into documents with default metadata."""

    faq_path = tmp_path / "faq.json"
    faq_path.write_text(
        (
            "["
            '{"question": "食堂几点关门？", '
            '"answer": "工作日 20:30。", '
            '"keywords": ["食堂", "时间"]}'
            "]"
        ),
        encoding="utf-8",
    )

    documents = load_documents(tmp_path)

    assert len(documents) == 1
    assert documents[0].metadata["source_type"] == "json"
    assert documents[0].metadata["question"] == "食堂几点关门？"
    assert "关键词：食堂、时间" in documents[0].text


def test_load_documents_supports_normalized_document_json(
    tmp_path: Path,
) -> None:
    """Load normalized JSON records as direct retrievable documents."""

    document_path = tmp_path / "schedule.json"
    document_path.write_text(
        json_string := (
            "{"
            '"documents": ['
            "{"
            '"title": "计算机学院 2025-2026-2 课表", '
            '"content": "周一 1-2 节 数据结构与算法，A3-301。", '
            '"metadata": {'
            '"data_source": "knowledgebase", '
            '"document_kind": "schedule", '
            '"term": "2025-2026-2"'
            "}, "
            '"excluded_embed_metadata_keys": ["term"], '
            '"excluded_llm_metadata_keys": ["source_path"]'
            "}"
            "]"
            "}"
        ),
        encoding="utf-8",
    )
    del json_string

    documents = load_documents(tmp_path)

    assert len(documents) == 1
    assert documents[0].metadata["document_kind"] == "schedule"
    assert documents[0].metadata["term"] == "2025-2026-2"
    assert "标题：计算机学院 2025-2026-2 课表" in documents[0].text
    assert getattr(documents[0], "excluded_embed_metadata_keys") == ["term"]
    assert getattr(documents[0], "excluded_llm_metadata_keys") == ["source_path"]


def test_load_documents_merges_file_sidecar_metadata(tmp_path: Path) -> None:
    """Load raw text files with companion sidecar metadata."""

    text_path = tmp_path / "notice.txt"
    text_path.write_text("图书馆清明节开放时间调整。", encoding="utf-8")
    sidecar_path = tmp_path / "notice.txt.metadata.json"
    sidecar_path.write_text(
        (
            "{"
            '"metadata": {'
            '"data_source": "scut", '
            '"document_kind": "scut_notice", '
            '"published_at": "2026-04-01"'
            "}, "
            '"excluded_embed_metadata_keys": ["published_at"], '
            '"excluded_llm_metadata_keys": ["source_path"]'
            "}"
        ),
        encoding="utf-8",
    )

    documents = load_documents(tmp_path)

    assert len(documents) == 1
    assert documents[0].metadata["data_source"] == "scut"
    assert documents[0].metadata["document_kind"] == "scut_notice"
    assert documents[0].metadata["published_at"] == "2026-04-01"
    assert documents[0].metadata["source_path"].endswith("notice.txt")
    assert "开放时间调整" in documents[0].text
    assert "published_at" in getattr(
        documents[0], "excluded_embed_metadata_keys"
    )
    assert "source_path" in getattr(
        documents[0], "excluded_llm_metadata_keys"
    )


def test_loader_registry_routes_json_payload_strategies(
    tmp_path: Path,
) -> None:
    """Route JSON files to FAQ or normalized payload strategies."""

    faq_path = tmp_path / "faq.json"
    faq_path.write_text(
        '[{"question": "校医院几点开门？", "answer": "8:00。"}]',
        encoding="utf-8",
    )
    schedule_path = tmp_path / "schedule.json"
    schedule_path.write_text(
        (
            "{"
            '"documents": ['
            "{"
            '"title": "软件工程 2025-2026-2 课表", '
            '"content": "周三 3-4 节 软件测试。"'
            "}"
            "]"
            "}"
        ),
        encoding="utf-8",
    )

    registry = build_default_loader_registry()
    assert isinstance(registry.resolve_strategy(faq_path), FaqJsonLoaderStrategy)
    assert isinstance(
        registry.resolve_strategy(schedule_path),
        NormalizedJsonLoaderStrategy,
    )
    faq_documents = registry.load_documents_for_path(faq_path)
    schedule_documents = registry.load_documents_for_path(schedule_path)

    assert len(faq_documents) == 1
    assert faq_documents[0].metadata["question"] == "校医院几点开门？"
    assert len(schedule_documents) == 1
    assert "标题：软件工程 2025-2026-2 课表" in schedule_documents[0].text
    assert schedule_documents[0].metadata["document_index"] == 1


def test_loader_registry_supports_csv_faq_documents(tmp_path: Path) -> None:
    """Load FAQ CSV rows through the default loader registry."""

    csv_path = tmp_path / "faq.csv"
    csv_path.write_text(
        "question,answer,keywords\n宿舍什么时候关门？,23:30,宿舍\n",
        encoding="utf-8",
    )

    registry = build_default_loader_registry()
    assert isinstance(registry.resolve_strategy(csv_path), CsvFaqLoaderStrategy)
    documents = registry.load_documents_for_path(csv_path)

    assert len(documents) == 1
    assert documents[0].metadata["faq_index"] == 1
    assert "答案：23:30" in documents[0].text


def test_loader_registry_routes_raw_files_by_strategy(tmp_path: Path) -> None:
    """Route raw files to the raw file loader strategy."""

    text_path = tmp_path / "notice.txt"
    text_path.write_text("今晚宿舍停水通知。", encoding="utf-8")

    registry = build_default_loader_registry()

    assert isinstance(registry.resolve_strategy(text_path), RawFileLoaderStrategy)