"""Validator — quality check every article before ingestion."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from dataclasses import dataclass, field
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# Minimum thresholds
MIN_CONTENT_LENGTH = 50
MIN_TITLE_LENGTH = 3


@dataclass
class ValidatedItem:
    """A single article that passed validation (or was flagged)."""
    title: str
    url: str
    content: str
    content_length: int
    source: str          # e.g. "教务处-通知公告"
    source_type: str     # "official_website" | "wechat" | "faq" | "guide"
    publish_date: str    # ISO 8601
    keywords: list[str] = field(default_factory=list)
    # Quality flags
    warnings: list[str] = field(default_factory=list)
    rejected: bool = False
    reject_reason: str = ""


class Validator:
    """Check quality of all articles under resource/."""

    def __init__(self, reject_log_path: str = "data/reject.log"):
        self.reject_log_path = Path(reject_log_path)
        self.reject_log_path.parent.mkdir(parents=True, exist_ok=True)
        self.rejects: list[dict] = []

    def validate_all(self, resource_dir: str = "knowledgeBase") -> list[ValidatedItem]:
        """Scan all meta.json files, return validated items. Rejects go to log."""
        resource_path = Path(resource_dir)
        items: list[ValidatedItem] = []
        total = 0

        for meta_path in resource_path.rglob("meta.json"):
            total += 1
            try:
                data = json.loads(meta_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeError):
                self._reject({"file": str(meta_path)}, "broken_json")
                continue

            item = self._validate_one(data, meta_path)
            if item.rejected:
                self._reject(data, item.reject_reason)
            else:
                items.append(item)

        self._write_reject_log()
        logger.info("Validator: %d total → %d pass / %d reject",
                    total, len(items), len(self.rejects))
        return items

    def _validate_one(self, data: dict, path: Path) -> ValidatedItem:
        warnings: list[str] = []

        # Title
        title = (data.get("title") or "").strip()
        if len(title) < MIN_TITLE_LENGTH:
            return ValidatedItem(
                title=title, url=data.get("url", ""), content=data.get("content", ""),
                content_length=len(data.get("content", "")),
                source=data.get("source", ""), source_type="",
                publish_date=data.get("publish_date", ""),
                rejected=True, reject_reason="title_too_short",
            )

        # Content
        content = (data.get("content") or "").strip()
        content_length = len(content)
        if content_length < MIN_CONTENT_LENGTH:
            return ValidatedItem(
                title=title, url=data.get("url", ""), content=content,
                content_length=content_length,
                source=data.get("source", ""), source_type="",
                publish_date=data.get("publish_date", ""),
                rejected=True, reject_reason="content_too_short",
            )

        # Date
        publish_date = (data.get("publish_date") or data.get("date")
                        or data.get("publish_time") or "").strip()
        if not publish_date:
            warnings.append("missing_date")

        # Source type mapping
        source = data.get("source", "") or data.get("category", "")
        if not source:
            warnings.append("missing_source")

        st = data.get("source_type", "")
        if not st:
            # Infer from path: /resource/wechat/ → wechat, /resource/scut/ → official_website
            if "wechat" in str(path):
                st = "wechat"
            elif "scut" in str(path):
                st = "official_website"
            elif data.get("source_type") == "faq":
                st = "faq"
            elif data.get("source_type") == "guide":
                st = "guide"

        return ValidatedItem(
            title=title, url=data.get("url", ""), content=content,
            content_length=content_length, source=source,
            source_type=st, publish_date=publish_date,
            keywords=data.get("keywords", []),
            warnings=warnings,
        )

    def _reject(self, data: dict, reason: str):
        self.rejects.append({
            "title": data.get("title", "")[:80],
            "url": data.get("url", "")[:120],
            "reason": reason,
            "rejected_at": datetime.now(timezone.utc).isoformat(),
        })

    def _write_reject_log(self):
        if not self.rejects:
            return
        with open(self.reject_log_path, "w", encoding="utf-8") as f:
            for r in self.rejects:
                f.write(f"[{r['reason']}] {r['title'][:60]}  |  {r['url'][:100]}\n")
        logger.info("Reject log → %s (%d entries)", self.reject_log_path, len(self.rejects))
