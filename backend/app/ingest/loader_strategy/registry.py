"""Registry for routing file contexts to loader strategies."""

from pathlib import Path

from llama_index.core import Document

from app.ingest.loader_strategy.base import DocumentLoaderStrategy
from app.ingest.loader_strategy.base import LoaderContext
from app.ingest.loader_strategy.faq_csv import CsvFaqLoaderStrategy
from app.ingest.loader_strategy.faq_json import FaqJsonLoaderStrategy
from app.ingest.loader_strategy.normalized_json import (
    NormalizedJsonLoaderStrategy,
)
from app.ingest.loader_strategy.raw_file import RawFileLoaderStrategy


class LoaderRegistry:
    """Route file contexts to the first matching loader strategy."""

    def __init__(self, strategies: list[DocumentLoaderStrategy]) -> None:
        self._strategies = strategies

    def resolve_strategy(self, path: Path) -> DocumentLoaderStrategy | None:
        """Resolve the strategy that should handle the given file path."""

        return self._resolve_context(LoaderContext(path))

    def load_documents_for_path(self, path: Path) -> list[Document]:
        """Load documents for one path through the first matching strategy."""

        context = LoaderContext(path)
        strategy = self._resolve_context(context)
        if strategy is None:
            return []
        return strategy.load_documents(context)

    def _resolve_context(
        self, context: LoaderContext
    ) -> DocumentLoaderStrategy | None:
        for strategy in self._strategies:
            if strategy.matches(context):
                return strategy
        return None


def build_default_loader_registry() -> LoaderRegistry:
    """Build the default registry for all supported loader strategies."""

    return LoaderRegistry(
        [
            FaqJsonLoaderStrategy(),
            NormalizedJsonLoaderStrategy(),
            CsvFaqLoaderStrategy(),
            RawFileLoaderStrategy(),
        ]
    )