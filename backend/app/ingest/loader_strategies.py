"""Strategy-based loaders for supported ingest file types."""

from abc import ABC, abstractmethod
import csv
import json
from pathlib import Path

from llama_index.core import Document, SimpleDirectoryReader

from app.ingest.loader_common import DOCUMENTS_KEY
from app.ingest.loader_common import EXCLUDED_EMBED_KEYS
from app.ingest.loader_common import EXCLUDED_LLM_KEYS
from app.ingest.loader_common import METADATA_KEY
from app.ingest.loader_common import apply_document_options
from app.ingest.loader_common import build_file_metadata
from app.ingest.loader_common import load_metadata_options
from app.ingest.loader_common import metadata_sidecar_path
from app.ingest.loader_common import normalize_string_list
from app.ingest.loader_common import with_default_file_metadata

JSON_EXTENSION = ".json"
CSV_EXTENSION = ".csv"
RAW_FILE_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}


class DocumentLoaderStrategy(ABC):
    """Strategy interface for converting one input file into documents."""

    @abstractmethod
    def supports_path(self, path: Path) -> bool:
        """Return whether this strategy supports the given file path."""

    @abstractmethod
    def load_documents(self, path: Path) -> list[Document]:
        """Load documents from the given file path."""


class JsonPayloadStrategy(ABC):
    """Strategy interface for converting one JSON payload into documents."""

    @abstractmethod
    def supports_payload(self, payload: object) -> bool:
        """Return whether this strategy supports the given JSON payload."""

    @abstractmethod
    def load_documents(self, path: Path, payload: object) -> list[Document]:
        """Load documents from the given JSON payload."""


class LoaderRegistry:
    """Registry that routes files to the first matching loader strategy."""

    def __init__(self, strategies: list[DocumentLoaderStrategy]) -> None:
        self._strategies = strategies

    def load_documents_for_path(self, path: Path) -> list[Document]:
        """Load documents for one path through the first matching strategy."""

        for strategy in self._strategies:
            if strategy.supports_path(path):
                return strategy.load_documents(path)
        return []


class JsonPayloadRegistry:
    """Registry that routes one JSON payload to a matching strategy."""

    def __init__(self, strategies: list[JsonPayloadStrategy]) -> None:
        self._strategies = strategies

    def load_documents(self, path: Path, payload: object) -> list[Document]:
        """Load documents for one JSON payload through a matching strategy."""

        for strategy in self._strategies:
            if strategy.supports_payload(payload):
                return strategy.load_documents(path, payload)
        return []


class JsonLoaderStrategy(DocumentLoaderStrategy):
    """File loader strategy for supported JSON schemas."""

    def __init__(
        self, payload_registry: JsonPayloadRegistry | None = None
    ) -> None:
        self._payload_registry = (
            payload_registry or build_default_json_payload_registry()
        )

    def supports_path(self, path: Path) -> bool:
        return path.suffix.lower() == JSON_EXTENSION

    def load_documents(self, path: Path) -> list[Document]:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return self._payload_registry.load_documents(path, payload)


class CsvFaqLoaderStrategy(DocumentLoaderStrategy):
    """File loader strategy for FAQ CSV inputs."""

    def supports_path(self, path: Path) -> bool:
        return path.suffix.lower() == CSV_EXTENSION

    def load_documents(self, path: Path) -> list[Document]:
        with path.open("r", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            return [
                _faq_record_to_document(record, path, index)
                for index, record in enumerate(reader, start=1)
            ]


class RawFileLoaderStrategy(DocumentLoaderStrategy):
    """File loader strategy for raw campus documents."""

    def supports_path(self, path: Path) -> bool:
        return path.suffix.lower() in RAW_FILE_EXTENSIONS

    def load_documents(self, path: Path) -> list[Document]:
        options = load_metadata_options(metadata_sidecar_path(path))
        reader = SimpleDirectoryReader(
            input_files=[str(path)],
            filename_as_id=True,
            file_metadata=lambda filename: build_file_metadata(
                Path(filename),
                options,
            ),
        )

        documents = reader.load_data()
        for document in documents:
            apply_document_options(
                document,
                excluded_embed_metadata_keys=options[EXCLUDED_EMBED_KEYS],
                excluded_llm_metadata_keys=options[EXCLUDED_LLM_KEYS],
            )

        return documents


class FaqJsonPayloadStrategy(JsonPayloadStrategy):
    """JSON payload strategy for FAQ-style schemas."""

    def supports_payload(self, payload: object) -> bool:
        return _is_faq_payload(payload)

    def load_documents(self, path: Path, payload: object) -> list[Document]:
        if isinstance(payload, dict):
            records = payload.get("faqs", [])
        else:
            records = payload

        return [
            _faq_record_to_document(record, path, index)
            for index, record in enumerate(records, start=1)
        ]


class NormalizedJsonPayloadStrategy(JsonPayloadStrategy):
    """JSON payload strategy for normalized document schemas."""

    def supports_payload(self, payload: object) -> bool:
        return True

    def load_documents(self, path: Path, payload: object) -> list[Document]:
        records = _normalized_document_records(payload)
        return [
            _normalized_record_to_document(record, path, index)
            for index, record in enumerate(records, start=1)
        ]


def build_default_loader_registry() -> LoaderRegistry:
    """Build the default registry for all supported file strategies."""

    return LoaderRegistry(
        [
            JsonLoaderStrategy(),
            CsvFaqLoaderStrategy(),
            RawFileLoaderStrategy(),
        ]
    )


def build_default_json_payload_registry() -> JsonPayloadRegistry:
    """Build the default registry for supported JSON payload strategies."""

    return JsonPayloadRegistry(
        [
            FaqJsonPayloadStrategy(),
            NormalizedJsonPayloadStrategy(),
        ]
    )


def _faq_record_to_document(record: dict, path: Path, index: int) -> Document:
    """Convert a single FAQ record into a LlamaIndex document."""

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

    metadata = with_default_file_metadata(
        {
            "question": question,
            "faq_index": index,
        },
        path,
    )
    return Document(text=text, metadata=metadata)


def _normalized_record_to_document(
    record: dict, path: Path, index: int
) -> Document:
    """Convert a normalized document record into a LlamaIndex document."""

    text = _normalized_record_text(record)
    metadata = _normalized_record_metadata(record, path, index)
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
        if isinstance(record, dict) and _normalized_record_text(record)
    ]