from __future__ import annotations

import json
import hashlib
import logging
from pathlib import Path
from datetime import datetime, timezone

from src.crawler.config import CrawlConfig

logger = logging.getLogger(__name__)


class RawStorage:
    """Persist raw crawled data to disk, organized by source/date."""

    def __init__(self, config: CrawlConfig):
        self.config = config
        self.output_dir = config.output_path()
        self.index: list[dict] = []

    def save(self, fetch_result: dict, extracted: dict) -> str | None:
        """
        Save one crawled page.
        Returns the storage key (relative path) or None.
        """
        url = fetch_result["url"]
        key = self._url_key(url)
        page_dir = self.output_dir / key
        page_dir.mkdir(parents=True, exist_ok=True)

        record = {
            "url": url,
            "final_url": fetch_result.get("final_url", url),
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "status_code": fetch_result["status_code"],
            "encoding": fetch_result["encoding"],
            "content_type": fetch_result.get("content_type", ""),
            "title": extracted.get("title", ""),
            "text_length": len(extracted.get("text", "")),
            "links_count": len(extracted.get("links", [])),
            "storage_key": key,
        }

        # Write raw HTML
        html_path = page_dir / "raw.html"
        html_path.write_text(fetch_result["html"], encoding="utf-8")

        # Write extracted text
        text_path = page_dir / "extracted.txt"
        text_path.write_text(extracted.get("text", ""), encoding="utf-8")

        # Write metadata JSON
        meta_path = page_dir / "meta.json"
        meta_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

        # Write links list (for crawl continuation)
        links_path = page_dir / "links.json"
        links_path.write_text(
            json.dumps(extracted.get("links", []), ensure_ascii=False), encoding="utf-8"
        )

        self.index.append(record)
        logger.info(f"Saved: {key} — {record['title'][:60]}")
        return key

    def save_index(self):
        """Write the full crawl index."""
        idx_path = self.output_dir / "index.json"
        idx_path.write_text(
            json.dumps(self.index, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        logger.info(f"Index saved: {len(self.index)} pages to {idx_path}")

    @staticmethod
    def _url_key(url: str) -> str:
        """Derive a short filesystem-safe key from a URL."""
        h = hashlib.sha256(url.encode()).hexdigest()[:12]
        from urllib.parse import urlparse
        parsed = urlparse(url)
        path_bits = [b for b in parsed.path.strip("/").split("/") if b][:3]
        sanitized = "_".join(path_bits).replace(".", "_")[:60]
        if sanitized:
            return f"{sanitized}_{h}"
        else:
            return f"root_{h}"
