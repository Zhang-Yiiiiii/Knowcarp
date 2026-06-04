"""Cleaner — normalize text, strip HTML artifacts, unify date formats."""

from __future__ import annotations

import re
import logging
from datetime import datetime

from crawler.pipeline.validator import ValidatedItem

logger = logging.getLogger(__name__)

# HTML entities and tags that survived extraction
HTML_RE = re.compile(r"&[a-z]+;|<[^>]+>")
WHITESPACE_RE = re.compile(r"\n{3,}")
LEADING_WS_RE = re.compile(r"^[^\S\n]+", re.MULTILINE)
TRAILING_WS_RE = re.compile(r"[^\S\n]+$", re.MULTILINE)


class Cleaner:
    """Normalize validated items before dedup and storage."""

    def clean(self, items: list[ValidatedItem]) -> list[ValidatedItem]:
        cleaned: list[ValidatedItem] = []
        for item in items:
            item.content = self._clean_text(item.content)
            item.title = self._clean_text(item.title)
            item.publish_date = self._normalize_date(item.publish_date)
            cleaned.append(item)
        logger.info("Cleaner: %d items processed", len(cleaned))
        return cleaned

    # ── Text cleaning ───────────────────────────────────────────

    def _clean_text(self, text: str) -> str:
        if not text:
            return ""
        text = HTML_RE.sub("", text)
        text = LEADING_WS_RE.sub("", text)
        text = TRAILING_WS_RE.sub("", text)
        text = WHITESPACE_RE.sub("\n\n", text)
        return text.strip()

    # ── Date normalization ──────────────────────────────────────

    def _normalize_date(self, date_str: str) -> str:
        """Convert various date formats to ISO 8601 (YYYY-MM-DD)."""
        if not date_str:
            return ""
        date_str = date_str.strip()

        # Already ISO: 2026-05-20 or 2026-05-20T12:00:00
        if re.match(r"^\d{4}-\d{2}-\d{2}", date_str):
            return date_str[:10]

        # Chinese: 2026年05月20日
        m = re.match(r"(\d{4})年(\d{1,2})月(\d{1,2})日", date_str)
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"

        # Dotted: 2026.05.20
        m = re.match(r"(\d{4})\.(\d{2})\.(\d{2})", date_str)
        if m:
            return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"

        # Timestamp
        if date_str.isdigit() and len(date_str) >= 10:
            try:
                ts = int(date_str)
                if ts > 10000000000:  # milliseconds
                    ts = ts // 1000
                return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
            except (ValueError, OSError):
                pass

        return date_str  # Return as-is if we can't parse
