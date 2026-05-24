"""Normalized document helpers shared by structured JSON strategies."""

from pathlib import Path

from llama_index.core import Document

from app.ingest.loader_strategy.helpers import DOCUMENTS_KEY
from app.ingest.loader_strategy.helpers import EXCLUDED_EMBED_KEYS
from app.ingest.loader_strategy.helpers import EXCLUDED_LLM_KEYS
from app.ingest.loader_strategy.helpers import METADATA_KEY
from app.ingest.loader_strategy.helpers import apply_document_options
from app.ingest.loader_strategy.helpers import normalize_string_list
from app.ingest.loader_strategy.helpers import with_default_file_metadata


def normalized_documents_from_payload(
    path: Path, payload: object
) -> list[Document]:
    """Convert a normalized JSON payload into documents."""

    records = normalized_document_records(payload)
    return [
        normalized_record_to_document(record, path, index)
        for index, record in enumerate(records, start=1)
    ]


def has_normalized_records(payload: object) -> bool:
    """Return whether the payload contains normalized document records."""

    return bool(normalized_document_records(payload))


def normalized_record_to_document(
    record: dict, path: Path, index: int
) -> Document:
    """Convert one normalized record into a LlamaIndex document."""

    text = normalized_record_text(record)
    metadata = normalized_record_metadata(record, path, index)
    document = Document(text=text, metadata=metadata)
    apply_document_options(
        document,
        excluded_embed_metadata_keys=normalize_string_list(
            record.get(EXCLUDED_EMBED_KEYS, [])
        ),
        excluded_llm_metadata_keys=normalize_string_list(
            record.get(EXCLUDED_LLM_KEYS, [])
        ),
    )
    return document


def normalized_record_text(record: dict) -> str:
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


def normalized_record_metadata(record: dict, path: Path, index: int) -> dict:
    """Build metadata for a normalized document record."""

    metadata = {
        key: value
        for key, value in record.items()
        if key
        not in {
            "text",
            "title",
            "content",
            METADATA_KEY,
            EXCLUDED_EMBED_KEYS,
            EXCLUDED_LLM_KEYS,
        }
    }

    payload_metadata = record.get(METADATA_KEY, {})
    if isinstance(payload_metadata, dict):
        metadata.update(payload_metadata)

    metadata = with_default_file_metadata(metadata, path)
    metadata.setdefault("document_index", index)
    return metadata


def normalized_document_records(payload: object) -> list[dict]:
    """Extract normalized document records from a JSON payload."""

    records: object
    if isinstance(payload, dict) and isinstance(payload.get(DOCUMENTS_KEY), list):
        records = payload.get(DOCUMENTS_KEY, [])
    elif isinstance(payload, dict):
        records = [payload]
    elif isinstance(payload, list):
        records = payload
    else:
        return []

    return [
        record
        for record in records
        if isinstance(record, dict) and normalized_record_text(record)
    ]