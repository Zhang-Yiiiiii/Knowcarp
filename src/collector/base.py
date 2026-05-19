from abc import ABC, abstractmethod
from pathlib import Path
from src.collector.schema import RawItem


class BaseCollector(ABC):
    """Abstract collector. Subclass to implement specific source types."""

    def __init__(self, source: str, category: str, **kwargs):
        self.source = source
        self.category = category
        self.kwargs = kwargs

    @abstractmethod
    def collect(self) -> list[RawItem]:
        """Collect all items from this source. Returns normalized RawItem list."""
        ...

    def validate(self, items: list[RawItem]) -> list[str]:
        """Run basic validation. Returns list of error messages."""
        errors: list[str] = []
        for i, item in enumerate(items):
            if not item.title.strip():
                errors.append(f"[{self.source}] item {i}: empty title")
            if not item.content.strip():
                errors.append(f"[{self.source}] item {i}: empty content")
        return errors
