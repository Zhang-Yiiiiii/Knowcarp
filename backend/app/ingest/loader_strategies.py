"""Compatibility facade for the loader strategy package."""

from app.ingest.loader_strategy import CsvFaqLoaderStrategy
from app.ingest.loader_strategy import DocumentLoaderStrategy
from app.ingest.loader_strategy import FaqJsonLoaderStrategy
from app.ingest.loader_strategy import LoaderContext
from app.ingest.loader_strategy import LoaderRegistry
from app.ingest.loader_strategy import NormalizedJsonLoaderStrategy
from app.ingest.loader_strategy import RawFileLoaderStrategy
from app.ingest.loader_strategy import build_default_loader_registry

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