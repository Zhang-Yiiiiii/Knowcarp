from __future__ import annotations

import re
import logging
from collections import deque
from urllib.parse import urlparse

from src.crawler.config import CrawlConfig

logger = logging.getLogger(__name__)


class URLScheduler:
    """
    Manages the URL frontier: queue, dedup, depth tracking, domain/path filtering.
    """

    def __init__(self, config: CrawlConfig):
        self.config = config
        self.queue: deque[tuple[str, int]] = deque()  # (url, depth)
        self.seen: set[str] = set()
        self._include_res = self._compile_patterns(config.url_include_patterns)
        self._exclude_res = self._compile_patterns(config.url_exclude_patterns)

        for url in config.seed_urls:
            self.add(url, depth=0)

    @staticmethod
    def _compile_patterns(patterns: list[str]) -> list[re.Pattern]:
        return [re.compile(p) for p in patterns]

    def add(self, url: str, depth: int):
        url = self._normalize(url)
        if url in self.seen:
            return
        if not self._is_allowed_domain(url):
            return
        if not self._matches_patterns(url):
            return
        self.seen.add(url)
        self.queue.append((url, depth))

    def has_next(self) -> bool:
        return len(self.queue) > 0

    def next(self) -> tuple[str, int] | None:
        if not self.queue:
            return None
        return self.queue.popleft()

    def size(self) -> int:
        return len(self.queue)

    def _normalize(self, url: str) -> str:
        """Strip fragment, trailing slash, and common tracking params."""
        # Remove fragment
        if "#" in url:
            url = url.split("#")[0]
        # Remove common tracking params
        for param in ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term",
                       "from", "isappinstalled", "code", "state"):
            url = re.sub(rf"[&?]{param}=[^&]*", "", url, flags=re.IGNORECASE)
        # Fix trailing ? or &
        url = re.sub(r"[?&]$", "", url)
        return url

    def _is_allowed_domain(self, url: str) -> bool:
        if not self.config.allowed_domains:
            return True
        netloc = urlparse(url).netloc.lower()
        # Remove port if present
        netloc = netloc.split(":")[0]
        for domain in self.config.allowed_domains:
            if netloc == domain or netloc.endswith("." + domain):
                return True
        return False

    def _matches_patterns(self, url: str) -> bool:
        """URL must match at least one include pattern (if any) and no exclude patterns."""
        if self._exclude_res and any(p.search(url) for p in self._exclude_res):
            return False
        if self._include_res:
            return any(p.search(url) for p in self._include_res)
        return True
