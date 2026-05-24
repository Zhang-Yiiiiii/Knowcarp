"""Abstract base classes and context objects for loader strategies."""

from __future__ import annotations

from abc import ABC, abstractmethod
import json
from pathlib import Path

from llama_index.core import Document


class LoaderContext:
    """Cacheable file context shared across strategy matching and loading."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._json_loaded = False
        self._json_payload: object | None = None

    @property
    def suffix(self) -> str:
        """Return the lowercase file suffix for the current path."""

        return self.path.suffix.lower()

    def has_path_hint(self, hints: set[str]) -> bool:
        """Return whether any path segment or stem contains one hint."""

        lowered_parts = [part.lower() for part in self.path.parts]
        lowered_parts.append(self.path.stem.lower())
        return any(
            hint in part for hint in hints for part in lowered_parts
        )

    def load_json_payload(self) -> object:
        """Load and cache the JSON payload for the current path."""

        if not self._json_loaded:
            self._json_payload = json.loads(self.path.read_text(encoding="utf-8"))
            self._json_loaded = True
        return self._json_payload


class DocumentLoaderStrategy(ABC):
    """Abstract base class for one concrete loader strategy."""

    @abstractmethod
    def matches(self, context: LoaderContext) -> bool:
        """Return whether this strategy should handle the context."""

    @abstractmethod
    def load_documents(self, context: LoaderContext) -> list[Document]:
        """Load documents for the given file context."""


class JsonDocumentLoaderStrategy(DocumentLoaderStrategy):
    """Base class for strategies that handle JSON input files."""

    def matches(self, context: LoaderContext) -> bool:
        if context.suffix != ".json":
            return False
        payload = context.load_json_payload()
        return self.matches_json(context, payload)

    def load_documents(self, context: LoaderContext) -> list[Document]:
        payload = context.load_json_payload()
        return self.load_from_payload(context, payload)

    @abstractmethod
    def matches_json(self, context: LoaderContext, payload: object) -> bool:
        """Return whether this strategy should handle the JSON payload."""

    @abstractmethod
    def load_from_payload(
        self, context: LoaderContext, payload: object
    ) -> list[Document]:
        """Load documents from the JSON payload."""