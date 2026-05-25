"""Sync normalized knowledgeBase artifacts into data/raw."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import json
from pathlib import Path
import shutil


_SCUT_DIR = "scut"
_SCHEDULE_DIR = "schedule"
_EXAM_DIR = "exam_materials"
_FILES_DIR = "files"
_SCHEDULE_SOURCE_DIR = "课表"
_EXAM_SOURCE_DIR = "考试资料"


@dataclass
class KnowledgeBaseSyncResult:
    """Summary returned after knowledgeBase sync finishes."""

    output_dir: str
    scut_documents: int = 0
    skipped_scut_documents: int = 0
    schedule_documents: int = 0
    exam_documents: int = 0

    def model_dump(self) -> dict[str, object]:
        """Return a JSON-serializable dict for CLI output."""

        return asdict(self)


def sync_knowledgebase(
    knowledgebase_dir: Path,
    output_dir: Path,
    *,
    min_text_length: int = 100,
    reset_output: bool = True,
) -> KnowledgeBaseSyncResult:
    """Sync knowledgeBase sources into normalized data/raw artifacts.

    Args:
        knowledgebase_dir: Root directory containing crawler outputs.
        output_dir: Destination directory under data/raw.
        min_text_length: Minimum compact text length for scut articles.
        reset_output: Whether to clear the previous sync output first.

    Returns:
        A summary of synced document counts.

    Raises:
        FileNotFoundError: Raised when the source knowledgeBase root is missing.
    """

    if not knowledgebase_dir.exists():
        raise FileNotFoundError(f"knowledgeBase 目录不存在：{knowledgebase_dir}")

    if reset_output and output_dir.exists():
        shutil.rmtree(output_dir)

    output_dir.mkdir(parents=True, exist_ok=True)

    result = KnowledgeBaseSyncResult(output_dir=str(output_dir))
    (
        result.scut_documents,
        result.skipped_scut_documents,
    ) = _sync_scut_articles(
        source_dir=knowledgebase_dir / _SCUT_DIR,
        output_dir=output_dir / _SCUT_DIR,
        min_text_length=min_text_length,
    )
    result.schedule_documents = _sync_schedules(
        source_dir=knowledgebase_dir / _FILES_DIR / _SCHEDULE_SOURCE_DIR,
        output_dir=output_dir / _SCHEDULE_DIR,
    )
    result.exam_documents = _sync_exam_materials(
        source_dir=knowledgebase_dir / _FILES_DIR / _EXAM_SOURCE_DIR,
        output_dir=output_dir / _EXAM_DIR,
    )
    return result


def _sync_scut_articles(
    *,
    source_dir: Path,
    output_dir: Path,
    min_text_length: int,
) -> tuple[int, int]:
    """Sync scut extracted texts and metadata sidecars."""

    if not source_dir.exists():
        return 0, 0

    synced_count = 0
    skipped_count = 0
    seen_urls: set[str] = set()

    for meta_path in sorted(source_dir.rglob("meta.json")):
        text_path = meta_path.with_name("extracted.txt")
        if not text_path.exists():
            skipped_count += 1
            continue

        metadata = _read_json_dict(meta_path)
        article_text = text_path.read_text(encoding="utf-8").strip()
        title = str(metadata.get("title", "")).strip()
        full_text = _prepend_title(title, article_text)
        compact_text = " ".join(full_text.split())
        if len(compact_text) < min_text_length:
            skipped_count += 1
            continue

        article_url = str(metadata.get("url", "")).strip()
        if article_url and article_url in seen_urls:
            skipped_count += 1
            continue
        if article_url:
            seen_urls.add(article_url)

        source_category = meta_path.parent.parent.name
        article_id = meta_path.parent.name
        target_text_path = output_dir / source_category / f"{article_id}.txt"
        target_text_path.parent.mkdir(parents=True, exist_ok=True)
        target_text_path.write_text(full_text, encoding="utf-8")

        target_sidecar = Path(f"{target_text_path}.metadata.json")
        target_sidecar.write_text(
            json.dumps(
                {
                    "metadata": _compact_metadata(
                        {
                            "data_source": "knowledgebase",
                            "document_kind": "scut_article",
                            "source_category": source_category,
                            "title": title,
                            "source": str(metadata.get("source", "")).strip(),
                            "url": article_url,
                            "published_at": _normalize_date(
                                str(metadata.get("collected_at", "")).strip()
                            ),
                            "upstream_source_type": str(
                                metadata.get("source_type", "")
                            ).strip(),
                            "origin_source_path": str(meta_path.parent),
                        }
                    ),
                    "excluded_embed_metadata_keys": [
                        "origin_source_path",
                        "url",
                    ],
                    "excluded_llm_metadata_keys": ["origin_source_path"],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        synced_count += 1

    return synced_count, skipped_count


def _sync_schedules(*, source_dir: Path, output_dir: Path) -> int:
    """Sync schedule JSON files into normalized document JSON."""

    if not source_dir.exists():
        return 0

    synced_count = 0
    for schedule_path in sorted(source_dir.rglob("*.json")):
        payload = _read_json_dict(schedule_path)
        academy = str(payload.get("学院", "")).strip() or schedule_path.parent.name
        major = str(payload.get("专业", "")).strip()
        term = str(payload.get("学期", "")).strip()
        courses = payload.get("课表", [])
        if not isinstance(courses, list) or not courses:
            continue

        target_path = output_dir / academy / schedule_path.name
        target_path.parent.mkdir(parents=True, exist_ok=True)
        normalized_payload = {
            "documents": [
                {
                    "text": _schedule_text(academy, major, term, courses),
                    "metadata": _compact_metadata(
                        {
                            "data_source": "knowledgebase",
                            "document_kind": "schedule",
                            "academy": academy,
                            "major": major,
                            "term": term,
                            "course_count": len(courses),
                            "course_days": _course_days(courses),
                            "origin_source_path": str(schedule_path),
                        }
                    ),
                    "excluded_embed_metadata_keys": [
                        "origin_source_path",
                    ],
                    "excluded_llm_metadata_keys": ["origin_source_path"],
                }
            ]
        }
        target_path.write_text(
            json.dumps(normalized_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        synced_count += 1

    return synced_count


def _sync_exam_materials(*, source_dir: Path, output_dir: Path) -> int:
    """Copy exam materials and emit metadata sidecars."""

    if not source_dir.exists():
        return 0

    synced_count = 0
    for file_path in sorted(source_dir.rglob("*.docx")):
        academy = file_path.parent.name
        target_path = output_dir / academy / file_path.name
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(file_path, target_path)

        course_name, material_type, year = _parse_exam_material_name(
            file_path.stem
        )
        sidecar_path = Path(f"{target_path}.metadata.json")
        sidecar_path.write_text(
            json.dumps(
                {
                    "metadata": _compact_metadata(
                        {
                            "data_source": "knowledgebase",
                            "document_kind": "exam_material",
                            "academy": academy,
                            "course_name": course_name,
                            "material_type": material_type,
                            "material_year": year,
                            "origin_source_path": str(file_path),
                        }
                    ),
                    "excluded_embed_metadata_keys": [
                        "origin_source_path",
                    ],
                    "excluded_llm_metadata_keys": ["origin_source_path"],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        synced_count += 1

    return synced_count


def _read_json_dict(path: Path) -> dict[str, object]:
    """Read one JSON file as a dict, defaulting to an empty mapping."""

    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        return payload
    return {}


def _prepend_title(title: str, content: str) -> str:
    """Prepend a title when the extracted text does not already start with it."""

    if not title:
        return content
    first_line = content.splitlines()[0].strip() if content.splitlines() else ""
    if first_line == title:
        return content
    return f"{title}\n{content}".strip()


def _normalize_date(value: str) -> str | None:
    """Normalize common date formats into ISO date strings."""

    if not value:
        return None

    cleaned = value.strip()
    for date_format in ("%Y-%m-%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(cleaned, date_format).date().isoformat()
        except ValueError:
            continue
    return cleaned


def _schedule_text(
    academy: str,
    major: str,
    term: str,
    courses: list[object],
) -> str:
    """Render schedule data into retrievable natural-language text."""

    title = "".join(part for part in [academy, major, term, "课表"] if part)
    lines = [f"标题：{title}"]
    if academy:
        lines.append(f"学院：{academy}")
    if major:
        lines.append(f"专业：{major}")
    if term:
        lines.append(f"学期：{term}")
    lines.append("课程安排：")

    for course in courses:
        if not isinstance(course, dict):
            continue
        day = str(course.get("星期", "")).strip()
        lesson = str(course.get("节次", "")).strip()
        course_name = str(course.get("课程名称", "")).strip()
        teacher = str(course.get("教师", "")).strip()
        classroom = str(course.get("教室", "")).strip()
        weeks = str(course.get("周次", "")).strip()

        details = []
        if teacher:
            details.append(f"教师 {teacher}")
        if classroom:
            details.append(f"地点 {classroom}")
        if weeks:
            details.append(f"周次 {weeks}")

        normalized_lesson = lesson
        if lesson.endswith("节") and not lesson.endswith(" 节"):
            normalized_lesson = f"{lesson[:-1]} 节"
        time_label = " ".join(
            part for part in [f"周{day}" if day else "", normalized_lesson] if part
        )
        detail_text = "，".join(details)
        lines.append(
            f"- {time_label}：{course_name}。{detail_text}".rstrip("。") + "。"
        )

    return "\n".join(lines).strip()


def _course_days(courses: list[object]) -> str:
    """Collect unique schedule weekdays into a compact string."""

    days: list[str] = []
    for course in courses:
        if not isinstance(course, dict):
            continue
        day = str(course.get("星期", "")).strip()
        if day and day not in days:
            days.append(day)
    return "、".join(days)


def _parse_exam_material_name(stem: str) -> tuple[str, str | None, str | None]:
    """Parse course name, material type, and year from one file stem."""

    parts = [part.strip() for part in stem.split("_") if part.strip()]
    if not parts:
        return stem, None, None
    course_name = parts[0]
    material_type = parts[1] if len(parts) >= 2 else None
    year = parts[2] if len(parts) >= 3 else None
    return course_name, material_type, year


def _compact_metadata(metadata: dict[str, object]) -> dict[str, object]:
    """Drop empty values from metadata payloads before writing sidecars."""

    return {
        key: value
        for key, value in metadata.items()
        if value not in (None, "", [], {})
    }