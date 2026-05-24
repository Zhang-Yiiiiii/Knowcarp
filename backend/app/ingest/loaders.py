"""Document loaders for FAQ, normalized JSON, and campus documents."""

import csv
import json
from pathlib import Path

from llama_index.core import Document, SimpleDirectoryReader

_DOCUMENTS_KEY = "documents"
_METADATA_KEY = "metadata"
_EXCLUDED_EMBED_KEYS = "excluded_embed_metadata_keys"
_EXCLUDED_LLM_KEYS = "excluded_llm_metadata_keys"
_METADATA_SIDECAR_SUFFIX = ".metadata.json"

FAQ_EXTENSIONS = {".json", ".csv"}
FILE_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}


def load_documents(data_dir: Path) -> list[Document]:
    """Load supported FAQ and document files from a directory tree.

    Args:
        data_dir: Root directory that contains FAQ files and raw documents.

    Returns:
        A flat list of LlamaIndex documents built from supported files.

    Raises:
        FileNotFoundError: Raised when the input directory does not exist.
    """

    if not data_dir.exists():
        raise FileNotFoundError(f"数据目录不存在：{data_dir}")

    documents: list[Document] = []
    raw_files: list[Path] = []

    for path in sorted(data_dir.rglob("*")):
        if not path.is_file():
            continue
        if _is_metadata_sidecar(path):
            continue

        suffix = path.suffix.lower()
        if suffix in FAQ_EXTENSIONS:
            documents.extend(_load_structured_documents(path))
        elif suffix in FILE_EXTENSIONS:
            raw_files.append(path)

    if raw_files:
        documents.extend(_load_raw_file_documents(raw_files))

    return documents


def _load_structured_documents(path: Path) -> list[Document]:
    """Dispatch structured loading by file extension."""

    if path.suffix.lower() == ".json":
        return _load_json_documents(path)
    return _load_csv_faq(path)


def _load_json_documents(path: Path) -> list[Document]:
    """Load FAQ or normalized documents from a JSON file.

    Args:
        path: JSON file path containing FAQ or normalized records.

    Returns:
        A list of documents converted from the JSON payload.
    """

    payload = json.loads(path.read_text(encoding="utf-8"))
    if _is_faq_payload(payload):
        return _load_json_faq(path, payload)
    return _load_normalized_json_documents(path, payload)


def _load_json_faq(path: Path, payload: object) -> list[Document]:
    """Load FAQ documents from a JSON payload."""

    if isinstance(payload, dict):
        records = payload.get("faqs", [])
    else:
        records = payload

    return [
        _faq_record_to_document(record, path, index)
        for index, record in enumerate(records, start=1)
    ]


def _load_normalized_json_documents(
    path: Path, payload: object
) -> list[Document]:
    """Load normalized documents from a JSON payload."""

    records = _normalized_document_records(payload)
    return [
        _normalized_record_to_document(record, path, index)
        for index, record in enumerate(records, start=1)
    ]


def _load_csv_faq(path: Path) -> list[Document]:
    """Load FAQ documents from a CSV file.

    Args:
        path: CSV file path containing FAQ rows.

    Returns:
        A list of documents converted from the CSV FAQ rows.
    """

    with path.open("r", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        return [
            _faq_record_to_document(record, path, index)
            for index, record in enumerate(reader, start=1)
        ]


def _load_raw_file_documents(raw_files: list[Path]) -> list[Document]:
    """Load raw file documents and merge sidecar metadata when present."""

    sidecar_options = {
        str(path): _load_metadata_options(_metadata_sidecar_path(path))
        for path in raw_files
    }

    reader = SimpleDirectoryReader(
        input_files=[str(path) for path in raw_files],
        filename_as_id=True,
        file_metadata=lambda filename: _file_metadata(
            Path(filename),
            sidecar_options.get(str(Path(filename))),
        ),
    )

    documents = reader.load_data()
    for document in documents:
        source_path = Path(str(document.metadata.get("source_path", "")))
        options = sidecar_options.get(str(source_path))
        if options is None:
            continue
        _apply_document_options(
            document,
            excluded_embed_metadata_keys=options[_EXCLUDED_EMBED_KEYS],
            excluded_llm_metadata_keys=options[_EXCLUDED_LLM_KEYS],
        )

    return documents


def _faq_record_to_document(record: dict, path: Path, index: int) -> Document:
    """Convert a single FAQ record into a LlamaIndex document.

    Args:
        record: Raw FAQ mapping read from JSON or CSV.
        path: Source file path of the FAQ record.
        index: One-based record index inside the source file.

    Returns:
        A document with normalized text and source metadata.
    """

    question = str(record.get("question", "")).strip()
    answer = str(record.get("answer", "")).strip()
    keywords = record.get("keywords", [])

    if isinstance(keywords, str):
        keyword_list = [item.strip() for item in keywords.split(",") if item.strip()]
    else:
        keyword_list = [str(item).strip() for item in keywords if str(item).strip()]

    text = f"问题：{question}\n答案：{answer}"
    if keyword_list:
        text += f"\n关键词：{'、'.join(keyword_list)}"

    return Document(
        text=text,
        metadata={
            "source_path": str(path),
            "file_name": path.name,
            "source_type": path.suffix.lower().lstrip("."),
            "question": question,
            "faq_index": index,
        },
    )


def _normalized_record_to_document(
    record: dict, path: Path, index: int
) -> Document:
    """Convert a normalized document record into a LlamaIndex document."""

    text = _normalized_record_text(record)
    metadata = _normalized_record_metadata(record, path, index)
    document = Document(text=text, metadata=metadata)
    _apply_document_options(
        document,
        excluded_embed_metadata_keys=_normalize_string_list(
            record.get(_EXCLUDED_EMBED_KEYS, [])
        ),
        excluded_llm_metadata_keys=_normalize_string_list(
            record.get(_EXCLUDED_LLM_KEYS, [])
        ),
    )
    return document


def _normalized_record_text(record: dict) -> str:
    """Build the text field for a normalized record."""

    text = str(record.get("text", "")).strip()
    if text:
        return text

    title = str(record.get("title", "")).strip()
    content = str(record.get("content", "")).strip()
    parts = []
    if title:
        parts.append(f"标题：{title}")
    if content:
        parts.append(content)
    return "\n".join(parts).strip()


def _normalized_record_metadata(record: dict, path: Path, index: int) -> dict:
    """Build metadata for a normalized document record."""

    metadata = {
        key: value
        for key, value in record.items()
        if key
        not in {
            "text",
            "title",
            "content",
            _METADATA_KEY,
            _EXCLUDED_EMBED_KEYS,
            _EXCLUDED_LLM_KEYS,
        }
    }

    payload_metadata = record.get(_METADATA_KEY, {})
    if isinstance(payload_metadata, dict):
        metadata.update(payload_metadata)

    metadata.setdefault("source_path", str(path))
    metadata.setdefault("file_name", path.name)
    metadata.setdefault("source_type", path.suffix.lower().lstrip("."))
    metadata.setdefault("document_index", index)
    return metadata


def _is_faq_payload(payload: object) -> bool:
    """Return whether the JSON payload matches the FAQ schema."""

    if isinstance(payload, dict):
        return isinstance(payload.get("faqs"), list)

    if not isinstance(payload, list):
        return False
    if not payload:
        return True
    return all(_is_faq_record(record) for record in payload)


def _is_faq_record(record: object) -> bool:
    """Return whether a record looks like an FAQ row."""

    return isinstance(record, dict) and (
        "question" in record or "answer" in record
    )


def _normalized_document_records(payload: object) -> list[dict]:
    """Extract normalized document records from a JSON payload."""

    records: object
    if isinstance(payload, dict) and isinstance(payload.get(_DOCUMENTS_KEY), list):
        records = payload.get(_DOCUMENTS_KEY, [])
    elif isinstance(payload, dict):
        records = [payload]
    elif isinstance(payload, list):
        records = payload
    else:
        return []

    return [
        record
        for record in records
        if isinstance(record, dict) and _normalized_record_text(record)
    ]


def _is_metadata_sidecar(path: Path) -> bool:
    """Return whether the path points to a metadata sidecar file."""

    return path.name.endswith(_METADATA_SIDECAR_SUFFIX)


def _metadata_sidecar_path(path: Path) -> Path:
    """Return the metadata sidecar path for a raw file."""

    return Path(f"{path}{_METADATA_SIDECAR_SUFFIX}")


def _load_metadata_options(path: Path) -> dict[str, object]:
    """Load metadata sidecar options for one raw file."""

    if not path.exists():
        return {
            _METADATA_KEY: {},
            _EXCLUDED_EMBED_KEYS: [],
            _EXCLUDED_LLM_KEYS: [],
        }

    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return {
            _METADATA_KEY: {},
            _EXCLUDED_EMBED_KEYS: [],
            _EXCLUDED_LLM_KEYS: [],
        }

    metadata = {
        key: value
        for key, value in payload.items()
        if key not in {_METADATA_KEY, _EXCLUDED_EMBED_KEYS, _EXCLUDED_LLM_KEYS}
    }
    nested_metadata = payload.get(_METADATA_KEY, {})
    if isinstance(nested_metadata, dict):
        metadata.update(nested_metadata)

    return {
        _METADATA_KEY: metadata,
        _EXCLUDED_EMBED_KEYS: _normalize_string_list(
            payload.get(_EXCLUDED_EMBED_KEYS, [])
        ),
        _EXCLUDED_LLM_KEYS: _normalize_string_list(
            payload.get(_EXCLUDED_LLM_KEYS, [])
        ),
    }


def _file_metadata(path: Path, options: dict[str, object] | None) -> dict:
    """Build file metadata merged with optional sidecar metadata."""

    metadata = {
        "source_path": str(path),
        "file_name": path.name,
        "source_type": path.suffix.lower().lstrip("."),
    }
    if options is None:
        return metadata

    payload_metadata = options.get(_METADATA_KEY, {})
    if isinstance(payload_metadata, dict):
        metadata.update(payload_metadata)
    metadata.setdefault("source_path", str(path))
    metadata.setdefault("file_name", path.name)
    metadata.setdefault("source_type", path.suffix.lower().lstrip("."))
    return metadata


def _apply_document_options(
    document: Document,
    *,
    excluded_embed_metadata_keys: list[str],
    excluded_llm_metadata_keys: list[str],
) -> None:
    """Apply metadata exclusion options to a document."""

    current_embed_keys = list(
        getattr(document, _EXCLUDED_EMBED_KEYS, []) or []
    )
    current_llm_keys = list(getattr(document, _EXCLUDED_LLM_KEYS, []) or [])
    setattr(
        document,
        _EXCLUDED_EMBED_KEYS,
        _merge_string_lists(current_embed_keys, excluded_embed_metadata_keys),
    )
    setattr(
        document,
        _EXCLUDED_LLM_KEYS,
        _merge_string_lists(current_llm_keys, excluded_llm_metadata_keys),
    )


def _normalize_string_list(value: object) -> list[str]:
    """Normalize a string or sequence-like value into a list of strings."""

    if isinstance(value, str):
        items = [item.strip() for item in value.split(",")]
        return [item for item in items if item]
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _merge_string_lists(left: list[str], right: list[str]) -> list[str]:
    """Merge two string lists while preserving order and uniqueness."""

    merged: list[str] = []
    for item in left + right:
        if item and item not in merged:
            merged.append(item)
    return merged
