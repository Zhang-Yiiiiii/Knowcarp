from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime, timezone


class SourceType(Enum):
    FAQ = "faq"
    GUIDE = "guide"
    OFFICIAL_WEBSITE = "official_website"
    WECHAT = "wechat"
    PDF = "pdf"
    MANUAL = "manual"


@dataclass
class RawItem:
    """A single collected knowledge item before chunking/embedding."""
    source: str
    source_type: SourceType
    category: str
    title: str
    content: str
    keywords: list[str] = field(default_factory=list)
    collected_at: str = ""
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.collected_at:
            self.collected_at = datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> dict:
        d = {
            "source": self.source,
            "source_type": self.source_type.value,
            "category": self.category,
            "title": self.title,
            "content": self.content,
            "keywords": self.keywords,
            "collected_at": self.collected_at,
        }
        d.update(self.metadata)
        return d
