"""Shared helper functions and constants for document loader strategies."""

from pathlib import Path

from llama_index.core import Document

DOCUMENTS_KEY = "documents"
METADATA_KEY = "metadata"
EXCLUDED_EMBED_KEYS = "excluded_embed_metadata_keys"
EXCLUDED_LLM_KEYS = "excluded_llm_metadata_keys"
METADATA_SIDECAR_SUFFIX = ".metadata.json"


def is_metadata_sidecar(path: Path) -> bool:
    """Return whether the path points to a metadata sidecar file."""

    return path.name.endswith(METADATA_SIDECAR_SUFFIX)


def metadata_sidecar_path(path: Path) -> Path:
    """Return the metadata sidecar path for a raw file."""

    return Path(f"{path}{METADATA_SIDECAR_SUFFIX}")


def build_base_metadata(path: Path) -> dict[str, str]:
    """Build the shared source metadata for one file path."""

    return {
        "source_path": str(path),
        "file_name": path.name,
        "source_type": path.suffix.lower().lstrip("."),
    }


def with_default_file_metadata(
    metadata: dict[str, object], path: Path
) -> dict[str, object]:
    """Return metadata merged with the default source fields."""

    merged = dict(metadata)
    defaults = build_base_metadata(path)
    merged.setdefault("source_path", defaults["source_path"])
    merged.setdefault("file_name", defaults["file_name"])
    merged.setdefault("source_type", defaults["source_type"])
    return merged


def load_metadata_options(path: Path) -> dict[str, object]:
    """Load metadata sidecar options for one raw file."""

    if not path.exists():
        return {
            METADATA_KEY: {},
            EXCLUDED_EMBED_KEYS: [],
            EXCLUDED_LLM_KEYS: [],
        }

    import json

    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return {
            METADATA_KEY: {},
            EXCLUDED_EMBED_KEYS: [],
            EXCLUDED_LLM_KEYS: [],
        }

    metadata = {
        key: value
        for key, value in payload.items()
        if key not in {METADATA_KEY, EXCLUDED_EMBED_KEYS, EXCLUDED_LLM_KEYS}
    }
    nested_metadata = payload.get(METADATA_KEY, {})
    if isinstance(nested_metadata, dict):
        metadata.update(nested_metadata)

    return {
        METADATA_KEY: metadata,
        EXCLUDED_EMBED_KEYS: normalize_string_list(
            payload.get(EXCLUDED_EMBED_KEYS, [])
        ),
        EXCLUDED_LLM_KEYS: normalize_string_list(
            payload.get(EXCLUDED_LLM_KEYS, [])
        ),
    }


def build_file_metadata(
    path: Path, options: dict[str, object] | None
) -> dict[str, object]:
    """Build file metadata merged with optional sidecar metadata."""

    metadata: dict[str, object] = {}
    if options is not None:
        payload_metadata = options.get(METADATA_KEY, {})
        if isinstance(payload_metadata, dict):
            metadata.update(payload_metadata)
    return with_default_file_metadata(metadata, path)


def apply_document_options(
    document: Document,
    *,
    excluded_embed_metadata_keys: list[str],
    excluded_llm_metadata_keys: list[str],
) -> None:
    """Apply metadata exclusion options to a document."""

    current_embed_keys = list(getattr(document, EXCLUDED_EMBED_KEYS, []) or [])
    current_llm_keys = list(getattr(document, EXCLUDED_LLM_KEYS, []) or [])
    setattr(
        document,
        EXCLUDED_EMBED_KEYS,
        merge_string_lists(current_embed_keys, excluded_embed_metadata_keys),
    )
    setattr(
        document,
        EXCLUDED_LLM_KEYS,
        merge_string_lists(current_llm_keys, excluded_llm_metadata_keys),
    )


def normalize_string_list(value: object) -> list[str]:
    """Normalize a string or sequence-like value into a list of strings."""

    if isinstance(value, str):
        items = [item.strip() for item in value.split(",")]
        return [item for item in items if item]
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def merge_string_lists(left: list[str], right: list[str]) -> list[str]:
    """Merge two string lists while preserving order and uniqueness."""

    merged: list[str] = []
    for item in left + right:
        if item and item not in merged:
            merged.append(item)
    return merged