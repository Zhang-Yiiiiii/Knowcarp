"""Tests for syncing knowledgeBase crawler outputs."""

from pathlib import Path
import sys
import zipfile

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.ingest.knowledgebase_sync import sync_knowledgebase
from app.ingest.loaders import load_documents


def test_sync_knowledgebase_writes_normalized_artifacts(tmp_path: Path) -> None:
    """Write expected sync outputs for scut, schedule, and exam sources."""

    knowledgebase_dir = _build_sample_knowledgebase(tmp_path)
    output_dir = tmp_path / "data" / "raw" / "knowledgebase"

    result = sync_knowledgebase(
        knowledgebase_dir,
        output_dir,
        min_text_length=10,
    )

    assert result.scut_documents == 1
    assert result.schedule_documents == 1
    assert result.exam_documents == 1
    assert (output_dir / "scut" / "教务处-通知公告" / "abc123.txt").exists()
    assert (
        output_dir
        / "scut"
        / "教务处-通知公告"
        / "abc123.txt.metadata.json"
    ).exists()
    assert (
        output_dir
        / "schedule"
        / "计算机科学与工程学院"
        / "2025-2026-2_课表.json"
    ).exists()
    assert (
        output_dir
        / "exam_materials"
        / "计算机科学与工程学院"
        / "数据结构_复习资料.docx"
    ).exists()
    assert (
        output_dir
        / "exam_materials"
        / "计算机科学与工程学院"
        / "数据结构_复习资料.docx.metadata.json"
    ).exists()


def test_synced_knowledgebase_outputs_are_loadable(tmp_path: Path) -> None:
    """Load synced outputs back through the standard loader pipeline."""

    knowledgebase_dir = _build_sample_knowledgebase(tmp_path)
    output_dir = tmp_path / "data" / "raw" / "knowledgebase"
    sync_knowledgebase(
        knowledgebase_dir,
        output_dir,
        min_text_length=10,
    )

    documents = load_documents(output_dir)
    assert len(documents) == 3

    documents_by_kind = {
        document.metadata.get("document_kind"): document
        for document in documents
    }
    scut_document = documents_by_kind["scut_article"]
    assert scut_document.metadata["published_at"] == "2024-04-17"
    assert "自主转专业工作" in scut_document.text

    schedule_document = documents_by_kind["schedule"]
    assert schedule_document.metadata["academy"] == "计算机科学与工程学院"
    assert "周一 1-2 节" in schedule_document.text

    exam_document = documents_by_kind["exam_material"]
    assert exam_document.metadata["course_name"] == "数据结构"
    assert exam_document.metadata["material_type"] == "复习资料"
    assert "数据结构复习重点" in exam_document.text


def _build_sample_knowledgebase(tmp_path: Path) -> Path:
    """Create one minimal sample knowledgeBase tree for sync tests."""

    knowledgebase_dir = tmp_path / "knowledgeBase"
    scut_dir = knowledgebase_dir / "scut" / "教务处-通知公告" / "abc123"
    scut_dir.mkdir(parents=True)
    (scut_dir / "meta.json").write_text(
        (
            "{"
            '"title": "关于本科生自主转专业的通知", '
            '"url": "https://jw.scut.edu.cn/example", '
            '"source": "教务处-通知公告", '
            '"collected_at": "2024.04.17", '
            '"source_type": "official_website"'
            "}"
        ),
        encoding="utf-8",
    )
    (scut_dir / "extracted.txt").write_text(
        "关于本科生自主转专业的通知\n"
        "发布时间：2024-04-17\n"
        "请各学院认真做好本科生自主转专业工作安排。",
        encoding="utf-8",
    )

    schedule_dir = (
        knowledgebase_dir
        / "files"
        / "课表"
        / "计算机科学与工程学院"
    )
    schedule_dir.mkdir(parents=True)
    (schedule_dir / "2025-2026-2_课表.json").write_text(
        (
            "{"
            '"学院": "计算机科学与工程学院", '
            '"专业": "计算机科学与技术", '
            '"学期": "2025-2026学年第2学期", '
            '"课表": ['
            "{"
            '"课程名称": "数据结构与算法", '
            '"教师": "张明", '
            '"星期": "一", '
            '"节次": "1-2节", '
            '"教室": "A3-301", '
            '"周次": "1-16周"'
            "}"
            "]"
            "}"
        ),
        encoding="utf-8",
    )

    exam_dir = (
        knowledgebase_dir
        / "files"
        / "考试资料"
        / "计算机科学与工程学院"
    )
    exam_dir.mkdir(parents=True)
    _write_minimal_docx(
        exam_dir / "数据结构_复习资料.docx",
        "数据结构复习重点：线性表、树、图。",
    )

    return knowledgebase_dir


def _write_minimal_docx(path: Path, text: str) -> None:
    """Write a minimal DOCX file that docx2txt can extract."""

    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            (
                "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
                "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">"
                "<Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/>"
                "<Default Extension=\"xml\" ContentType=\"application/xml\"/>"
                "<Override PartName=\"/word/document.xml\" "
                "ContentType=\"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml\"/>"
                "</Types>"
            ),
        )
        archive.writestr(
            "_rels/.rels",
            (
                "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
                "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">"
                "<Relationship Id=\"rId1\" "
                "Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\" "
                "Target=\"word/document.xml\"/>"
                "</Relationships>"
            ),
        )
        archive.writestr(
            "word/document.xml",
            (
                "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
                "<w:document xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\">"
                "<w:body><w:p><w:r><w:t>"
                f"{text}"
                "</w:t></w:r></w:p></w:body></w:document>"
            ),
        )