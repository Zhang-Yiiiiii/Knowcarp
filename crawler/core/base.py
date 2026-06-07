"""Base crawler — shared HTTP session, rate limiting, retry, and file storage."""

from __future__ import annotations

import csv
import json
import time
import random
import hashlib
import logging
from pathlib import Path
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

import requests
from bs4 import BeautifulSoup

if TYPE_CHECKING:
    from crawler.core.manifest import CrawlManifest

logger = logging.getLogger(__name__)


class BaseCrawler(ABC):
    """Abstract crawler foundation.

    Template method pattern: subclasses implement ``discover()`` and optionally
    override ``_extract_title()`` / ``_extract_content()`` for site-specific
    parsing. Each article is persisted as three files under
    ``output_dir/<hash>/``:

    - ``raw.html``      original HTML
    - ``extracted.txt``  cleaned text content
    - ``meta.json``      title, url, source, dates, content_length

    Args:
        output_dir: Where to save crawled files (e.g. ``resource/scut``).
        delay: Base delay in seconds between requests (jitter added).
        source_name: Human-readable label for this crawl source.
        manifest: Optional ``CrawlManifest`` for incremental (skip-known) mode.
    """

    source_type: str = "official_website"  # overridden by subclasses

    def __init__(self, output_dir: str, delay: float = 2.0, source_name: str = "",
                 manifest: CrawlManifest | None = None, stop_event=None):
        self.output_dir = Path(output_dir)
        self.delay = delay
        self.source_name = source_name
        self.session = self._build_session()
        self.seen_urls: set[str] = set()
        self.manifest = manifest
        self.stop_event = stop_event  # threading.Event, checked in run() loop

        # Load known URLs from manifest + existing files
        if manifest:
            state = manifest.get(source_name)
            self.seen_urls = state.urls_seen
        else:
            # Fallback: load from existing meta.json
            for mp in self.output_dir.rglob("meta.json"):
                try:
                    m = json.loads(mp.read_text(encoding="utf-8"))
                    if m.get("url"):
                        self.seen_urls.add(m["url"])
                except Exception:
                    pass

    # ── Subclass interface ──────────────────────────────────────

    @abstractmethod
    def discover(self) -> list[dict]:
        """Discover article URLs to crawl.

        Returns:
            list of dicts with keys ``url`` (required), ``title`` (optional),
            ``date`` (optional). Ordered newest-first for incremental mode.
        """
        ...

    def extract(self, html: str, url: str = "") -> tuple[str, str]:
        """Parse a single page's HTML into (title, content).

        Delegates to ``_extract_title`` and ``_extract_content`` which
        subclasses may override for site-specific selectors.
        """
        try:
            soup = BeautifulSoup(html, "lxml")
        except Exception:
            soup = BeautifulSoup(html, "html.parser")
        title = self._extract_title(soup)
        content = self._extract_content(soup)
        return title, content

    def _extract_title(self, soup: BeautifulSoup) -> str:
        """Override: return title string from parsed soup."""
        return ""

    def _extract_content(self, soup: BeautifulSoup) -> str:
        """Override: return cleaned text content from parsed soup."""
        return ""

    # ── Template method ─────────────────────────────────────────

    def run(self, incremental: bool = True):
        """Execute the crawl: discover → fetch → extract → save.

        Args:
            incremental: If True (default), stop crawling when a known URL
                is encountered, assuming articles are ordered newest-first.
        """
        logger.info("[%s] Discovering articles...", self.source_name)
        refs = self.discover()
        logger.info("[%s] %d articles to fetch", self.source_name, len(refs))

        new_urls: list[str] = []
        newest_id = ""
        last_date = ""
        count = 0

        for i, ref in enumerate(refs):
            if self.stop_event and self.stop_event.is_set():
                logger.info("[%s] Stop requested, breaking at %d/%d",
                           self.source_name, i + 1, len(refs))
                break
            url = ref["url"]
            if url in self.seen_urls:
                if incremental and count > 0:
                    logger.info("[%s] Hit known article at %d/%d, stopping incremental",
                               self.source_name, i + 1, len(refs))
                    break
                continue
            self.seen_urls.add(url)
            new_urls.append(url)

            self._rate_limit()
            html = self._fetch(url)
            if not html:
                logger.warning("[%s] fetch failed: %s", self.source_name, url[:80])
                continue

            try:
                title, content = self.extract(html, url)
            except Exception:
                logger.warning("[%s] extract failed: %s", self.source_name, url[:80])
                continue

            self._save(url, ref.get("title", title), ref.get("date", ""),
                       title or ref.get("title", ""), content, html)
            count += 1
            if not newest_id:
                newest_id = url
            if ref.get("date") and not last_date:
                last_date = ref["date"]
            if count % 20 == 0:
                logger.info("[%s] %d new", self.source_name, count)

        # Update manifest
        if self.manifest and new_urls:
            self.manifest.update(self.source_name, new_urls, newest_id, last_date)

        logger.info("[%s] DONE: %d new → %s", self.source_name, count, self.output_dir)

    # ── HTTP ────────────────────────────────────────────────────

    def _build_session(self) -> requests.Session:
        s = requests.Session()
        s.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "zh-CN,zh;q=0.9",
        })
        return s

    def _fetch(self, url: str, retries: int = 2) -> str | None:
        for attempt in range(retries + 1):
            try:
                resp = self.session.get(url, timeout=20, allow_redirects=True)
                if resp.status_code == 200:
                    if resp.apparent_encoding:
                        resp.encoding = resp.apparent_encoding
                    elif not resp.encoding or resp.encoding.lower() == "iso-8859-1":
                        resp.encoding = "utf-8"
                    return resp.text
                if resp.status_code == 403:
                    logger.warning("403 on %s, attempt %d", url[:80], attempt + 1)
                else:
                    logger.warning("%d on %s, attempt %d",
                                   resp.status_code, url[:80], attempt + 1)
                time.sleep(2 ** attempt)
            except requests.RequestException as e:
                logger.warning("Request error: %s (attempt %d)", e, attempt + 1)
                time.sleep(2 ** attempt)
        return None

    def _rate_limit(self):
        time.sleep(self.delay + random.uniform(0, self.delay * 0.5))

    # ── Storage ─────────────────────────────────────────────────

    def _save(self, url: str, ref_title: str, ref_date: str,
              title: str, content: str, html: str):
        h = hashlib.sha256(url.encode()).hexdigest()[:12]
        page_dir = self.output_dir / h
        page_dir.mkdir(parents=True, exist_ok=True)

        title = title or ref_title
        (page_dir / "raw.html").write_text(html, encoding="utf-8")
        (page_dir / "extracted.txt").write_text(content, encoding="utf-8")
        meta = {
            "title": title, "url": url, "source": self.source_name,
            "source_type": self.source_type,
            "publish_date": ref_date, "content": content,
            "content_length": len(content),
        }
        from datetime import datetime, timezone
        meta["fetched_at"] = datetime.now(timezone.utc).isoformat()
        (page_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        # Auto-append to index.csv
        self._update_index(h, title, url, ref_date, len(content))

    # ── Index ───────────────────────────────────────────────────

    def _update_index(self, dirname: str, title: str, url: str,
                      date: str, content_length: int):
        """Append a row to this source folder's index.csv."""
        idx = self.output_dir / "index.csv"
        is_new = not idx.exists()
        with open(idx, "a", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            if is_new:
                w.writerow(["dirname", "title", "url", "date", "content_length"])
            w.writerow([dirname, title, url, date, content_length])
