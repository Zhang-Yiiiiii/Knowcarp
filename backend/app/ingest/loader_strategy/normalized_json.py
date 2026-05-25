"""Normalized JSON loader strategy."""

from llama_index.core import Document

from app.ingest.loader_strategy.base import JsonDocumentLoaderStrategy
from app.ingest.loader_strategy.base import LoaderContext
from app.ingest.loader_strategy.normalized_support import (
    has_normalized_records,
)
from app.ingest.loader_strategy.normalized_support import (
    normalized_documents_from_payload,
)

NORMALIZED_PATH_HINTS = {
    "document",
    "documents",
    "schedule",
    "knowledgebase",
    "exam",
    "material",
}


class NormalizedJsonLoaderStrategy(JsonDocumentLoaderStrategy):
    """Load structured documents from normalized JSON inputs."""

    def matches_json(self, context: LoaderContext, payload: object) -> bool:
        return context.has_path_hint(NORMALIZED_PATH_HINTS) or has_normalized_records(
            payload
        )

    def load_from_payload(
        self, context: LoaderContext, payload: object
    ) -> list[Document]:
        return normalized_documents_from_payload(context.path, payload)
