"""Tests for structured loader normalization."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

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