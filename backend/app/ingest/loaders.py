"""Public entrypoint for supported ingest document loaders."""

from pathlib import Path

from llama_index.core import Document

from app.ingest.loader_strategy import build_default_loader_registry
from app.ingest.loader_strategy.helpers import is_metadata_sidecar

_DEFAULT_LOADER_REGISTRY = build_default_loader_registry()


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

    for path in sorted(data_dir.rglob("*")):
        if not path.is_file():
            continue
        if is_metadata_sidecar(path):
            continue

        documents.extend(_DEFAULT_LOADER_REGISTRY.load_documents_for_path(path))

    return documents
