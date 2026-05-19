from __future__ import annotations

import time
import random
import logging
from urllib.robotparser import RobotFileParser
from urllib.parse import urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from src.crawler.config import CrawlConfig

logger = logging.getLogger(__name__)


class Fetcher:
    """Handles HTTP fetching with rate limiting, retries, and encoding detection."""

    def __init__(self, config: CrawlConfig):
        self.config = config
        self.session = self._build_session()
        self._last_request_at = 0.0
        self._robots_cache: dict[str, RobotFileParser | None] = {}

    def _build_session(self) -> requests.Session:
        s = requests.Session()
        s.headers.update({
            "User-Agent": self.config.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.5",
            **self.config.custom_headers,
        })
        retry = Retry(
            total=self.config.max_retries,
            backoff_factor=0.5,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "HEAD"],
        )
        adapter = HTTPAdapter(max_retries=0, pool_connections=10, pool_maxsize=10)
        s.mount("https://", adapter)
        s.mount("http://", adapter)
        # Retry is set manually below to handle backoff ourselves
        return s

    def fetch(self, url: str) -> dict | None:
        """Fetch a single URL. Returns {url, status, html, encoding, headers} or None."""
        if not self._check_robots(url):
            logger.info(f"Blocked by robots.txt: {url}")
            return None

        self._rate_limit()
        logger.info(f"Fetching: {url}")

        for attempt in range(self.config.max_retries):
            try:
                resp = self.session.get(
                    url,
                    timeout=self.config.request_timeout,
                    allow_redirects=True,
                )
                resp.raise_for_status()

                # Detect encoding: content-type header > apparent > utf-8 fallback
                if resp.encoding and resp.encoding.lower() != "iso-8859-1":
                    encoding = resp.encoding
                else:
                    encoding = resp.apparent_encoding or "utf-8"

                return {
                    "url": resp.url,
                    "final_url": resp.url,
                    "status_code": resp.status_code,
                    "encoding": encoding,
                    "html": resp.text,
                    "headers": dict(resp.headers),
                    "content_type": resp.headers.get("Content-Type", ""),
                }

            except requests.Timeout:
                logger.warning(f"Timeout on {url} (attempt {attempt + 1})")
                time.sleep(2 ** attempt)
            except requests.HTTPError as e:
                if e.response is not None and e.response.status_code in (404, 410, 403):
                    logger.info(f"Non-retryable status on {url}: {e.response.status_code}")
                    return None
                logger.warning(f"HTTP error on {url}: {e} (attempt {attempt + 1})")
                time.sleep(2 ** attempt)
            except requests.RequestException as e:
                logger.warning(f"Request error on {url}: {e} (attempt {attempt + 1})")
                time.sleep(2 ** attempt)

        logger.error(f"Failed to fetch {url} after {self.config.max_retries} attempts")
        return None

    def _rate_limit(self):
        """Enforce per-request delay with jitter."""
        elapsed = time.monotonic() - self._last_request_at
        target_delay = self.config.delay_seconds + random.uniform(0, self.config.delay_jitter)
        if elapsed < target_delay:
            time.sleep(target_delay - elapsed)
        self._last_request_at = time.monotonic()

    def _check_robots(self, url: str) -> bool:
        if not self.config.respect_robots_txt:
            return True
        domain = urlparse(url).netloc
        if domain not in self._robots_cache:
            rp = RobotFileParser()
            rp.set_url(f"https://{domain}/robots.txt")
            try:
                rp.read()
                self._robots_cache[domain] = rp
            except Exception:
                self._robots_cache[domain] = None
                return True  # If we can't fetch robots.txt, allow
        rp = self._robots_cache.get(domain)
        if rp is None:
            return True
        return rp.can_fetch(self.config.user_agent, url)
