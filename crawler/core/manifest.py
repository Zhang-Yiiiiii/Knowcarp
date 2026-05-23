"""Crawl manifest.

Persistent JSON-based state tracker for incremental crawling. Records
every crawled URL per source so subsequent runs skip known articles.

Usage::

    from crawler.core.manifest import CrawlManifest
    m = CrawlManifest()
    m.update("图书馆-本馆资讯", ["url1", "url2"])
    m.is_new("图书馆-本馆资讯", "url3")  # True
    m.save()
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from datetime import datetime, timezone
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class SourceState:
    name: str
    last_crawl: str = ""
    articles_count: int = 0
    last_article_date: str = ""
    newest_id_seen: str = ""      # most recent article ID/URL
    urls_seen: set[str] = field(default_factory=set)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "last_crawl": self.last_crawl,
            "articles_count": self.articles_count,
            "last_article_date": self.last_article_date,
            "newest_id_seen": self.newest_id_seen,
            "urls_seen": list(self.urls_seen),
        }

    @classmethod
    def from_dict(cls, d: dict) -> SourceState:
        return cls(
            name=d.get("name", ""),
            last_crawl=d.get("last_crawl", ""),
            articles_count=d.get("articles_count", 0),
            last_article_date=d.get("last_article_date", ""),
            newest_id_seen=d.get("newest_id_seen", ""),
            urls_seen=set(d.get("urls_seen", [])),
        )


class CrawlManifest:
    """Persisted crawl state per source. Saved to resource/crawl_manifest.json."""

    def __init__(self, path: str = "knowledgeBase/crawl_manifest.json"):
        self.path = Path(path)
        self.sources: dict[str, SourceState] = {}
        self._load()

    def _load(self):
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for name, sd in data.get("sources", {}).items():
                self.sources[name] = SourceState.from_dict(sd)
            logger.info("Manifest loaded: %d sources", len(self.sources))

    def save(self):
        data = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "sources": {k: v.to_dict() for k, v in self.sources.items()},
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def get(self, name: str) -> SourceState:
        if name not in self.sources:
            self.sources[name] = SourceState(name=name)
        return self.sources[name]

    def update(self, name: str, new_urls: list[str], newest_id: str = "",
               last_date: str = ""):
        state = self.get(name)
        state.last_crawl = datetime.now(timezone.utc).isoformat()
        state.urls_seen.update(new_urls)
        state.articles_count = len(state.urls_seen)
        if newest_id:
            state.newest_id_seen = newest_id
        if last_date:
            state.last_article_date = last_date
        self.save()

    def is_new(self, source_name: str, url_or_id: str) -> bool:
        """Check if this URL/ID is new (not seen before)."""
        return url_or_id not in self.get(source_name).urls_seen
