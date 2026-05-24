"""Strategy package for routing ingest loaders by file context."""

from app.ingest.loader_strategy.base import DocumentLoaderStrategy
from app.ingest.loader_strategy.base import LoaderContext
from app.ingest.loader_strategy.faq_csv import CsvFaqLoaderStrategy
from app.ingest.loader_strategy.faq_json import FaqJsonLoaderStrategy
from app.ingest.loader_strategy.normalized_json import (
    NormalizedJsonLoaderStrategy,
)
from app.ingest.loader_strategy.raw_file import RawFileLoaderStrategy
from app.ingest.loader_strategy.registry import LoaderRegistry
from app.ingest.loader_strategy.registry import build_default_loader_registry

__all__ = [
    "CsvFaqLoaderStrategy",
    "DocumentLoaderStrategy",
    "FaqJsonLoaderStrategy",
    "LoaderContext",
    "LoaderRegistry",
    "NormalizedJsonLoaderStrategy",
    "RawFileLoaderStrategy",
    "build_default_loader_registry",
]
