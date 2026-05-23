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

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class BaseCrawler(ABC):
    """Shared foundation for all crawlers.

    Subclasses override discover() and extract() for site-specific logic.
    The run() template method orchestrates: discover → fetch → extract → save.
    """

    def __init__(self, output_dir: str, delay: float = 2.0, source_name: str = ""):
        self.output_dir = Path(output_dir)
        self.delay = delay
        self.source_name = source_name
        self.session = self._build_session()
        self.seen_urls: set[str] = set()

    # ── Subclass interface ──────────────────────────────────────

    @abstractmethod
    def discover(self) -> list[dict]:
        """Return list of {'url': ..., 'title': ..., 'date': ...} dicts."""
        ...

    def extract(self, html: str, url: str) -> tuple[str, str]:
        """Return (title, content) from raw HTML. Override per site."""
        soup = BeautifulSoup(html, "lxml")
        title = self._extract_title(soup)
        content = self._extract_content(soup)
        return title, content

    def _extract_title(self, soup: BeautifulSoup) -> str:
        return ""

    def _extract_content(self, soup: BeautifulSoup) -> str:
        return ""

    # ── Template method ─────────────────────────────────────────

    def run(self):
        logger.info("[%s] Discovering articles...", self.source_name)
        refs = self.discover()
        logger.info("[%s] %d articles to fetch", self.source_name, len(refs))

        count = 0
        for i, ref in enumerate(refs):
            url = ref["url"]
            if url in self.seen_urls:
                continue
            self.seen_urls.add(url)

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
            if count % 20 == 0:
                logger.info("[%s] %d/%d", self.source_name, count, len(refs))

        logger.info("[%s] DONE: %d articles → %s", self.source_name, count, self.output_dir)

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
                    resp.encoding = "utf-8"
                    return resp.text
                if resp.status_code == 403:
                    logger.warning("403 on %s, attempt %d", url[:80], attempt + 1)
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
            "publish_date": ref_date, "content": content,
            "content_length": len(content),
        }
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
