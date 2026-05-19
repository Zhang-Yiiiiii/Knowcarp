"""Compatibility wrappers for index build and load operations."""

from pathlib import Path

from llama_index.core import VectorStoreIndex

from app.models.schemas import BuildIndexResponse
from app.services.index_service import index_service


def configure_llama_index() -> None:
    """Apply the shared LlamaIndex configuration.

    Kept as a compatibility wrapper while callers migrate to IndexService.
    """

    index_service.configure()


def build_index_from_directory(
    data_dir: Path, reset_index: bool = True
) -> BuildIndexResponse:
    """Build a vector index from supported files under the given directory."""

    return index_service.build_index_from_directory(
        data_dir=data_dir,
        reset_index=reset_index,
    )


def load_index() -> VectorStoreIndex:
    """Load the persisted vector index from local storage."""

    return index_service.load_index()
