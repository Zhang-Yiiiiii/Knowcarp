"""Deduplicator — remove duplicate articles by title + content signature."""

from __future__ import annotations

import hashlib
import logging

from crawler.pipeline.validator import ValidatedItem

logger = logging.getLogger(__name__)


class Deduplicator:
    """Remove exact and near-duplicate articles.

    Signature: sha256(title[:100] + content[:500])
    Two articles with the same title prefix and content prefix are considered duplicates.
    """

    def deduplicate(self, items: list[ValidatedItem]) -> list[ValidatedItem]:
        seen: set[str] = set()
        unique: list[ValidatedItem] = []
        dupes = 0

        for item in items:
            sig = self._signature(item)
            if sig in seen:
                dupes += 1
                logger.debug("Duplicate: %s", item.title[:60])
                continue
            seen.add(sig)
            unique.append(item)

        logger.info("Deduplicator: %d → %d (%d duplicates removed)",
                    len(items), len(unique), dupes)
        return unique

    @staticmethod
    def _signature(item: ValidatedItem) -> str:
        key = f"{item.title.strip()[:100]}\n{item.content.strip()[:500]}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()
