from __future__ import annotations

import re
import time
import random
import logging
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

SOGOU_BASE = "https://weixin.sogou.com"


@dataclass
class WechatArticleRef:
    """Lightweight reference to a WeChat article discovered via search."""
    title: str
    url: str                    # Real mp.weixin.qq.com URL
    account: str                # 公众号名称
    snippet: str = ""
    date: str = ""


class SogouWechatSearcher:
    """
    Discover WeChat article URLs via Sogou WeChat Search.

    Two search modes:
      - search_articles(keyword)   — keyword-based article search (type=2)
      - search_by_account(name)    — search articles by account name

    Handles Sogou's JS redirect pages to resolve real mp.weixin.qq.com URLs.
    """

    # Anti-spider backoff config
    BACKOFF_BASE = 30   # seconds to wait when blocked
    BACKOFF_MAX = 120   # max backoff

    def __init__(self, delay: float = 8.0, max_pages: int = 20):
        self.delay = delay
        self.max_pages = max_pages
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.5",
        })
        self._initialized = False
        self._backoff_level = 0

    def _init_session(self):
        if not self._initialized:
            self.session.get(SOGOU_BASE, timeout=10)
            self._initialized = True

    # ── Public API ──────────────────────────────────────────────

    def search_articles(self, keyword: str, max_pages: int | None = None) -> list[WechatArticleRef]:
        """Search WeChat articles by keyword. Returns all article refs across pages."""
        return self._paginated_search(query=keyword, max_pages=max_pages)

    def search_by_account(self, account_name: str, max_pages: int | None = None) -> list[WechatArticleRef]:
        """Search articles from a specific account. Returns all article refs across pages."""
        return self._paginated_search(query=account_name, max_pages=max_pages)

    # ── Core search loop ────────────────────────────────────────

    def _paginated_search(self, query: str, max_pages: int | None = None) -> list[WechatArticleRef]:
        self._init_session()
        pages = max_pages if max_pages is not None else self.max_pages
        all_refs: list[WechatArticleRef] = []

        for page in range(1, pages + 1):
            url = f"{SOGOU_BASE}/weixin?type=2&query={quote(query)}&page={page}&ie=utf8"
            logger.info(f"Search page {page}: {url}")

            resp = self._get_with_backoff(url)
            if resp is None:
                logger.error(f"Gave up on page {page} after repeated blocks.")
                break

            if self._is_blocked(resp.text):
                logger.warning(f"Blocked on page {page}, backing off...")
                self._handle_block()
                resp = self._get_with_backoff(url)
                if resp is None or self._is_blocked(resp.text):
                    logger.error(f"Still blocked on page {page}, skipping.")
                    continue

            page_refs = self._parse_search_results(resp.text)
            if not page_refs:
                logger.info(f"No more results on page {page}, stopping.")
                break

            # Resolve each Sogou redirect → real WeChat URL
            resolved = 0
            for ref in page_refs:
                self._check_and_backoff()  # Pre-redirect check
                real_url = self._resolve_sogou_redirect(ref.url)
                if real_url:
                    ref.url = real_url
                    all_refs.append(ref)
                    resolved += 1
                time.sleep(random.uniform(2.0, 4.0))

            logger.info(f"Page {page}: {resolved}/{len(page_refs)} resolved (total {len(all_refs)})")
            time.sleep(self.delay + random.uniform(3.0, 7.0))

        return all_refs

    # ── Anti-spider helpers ─────────────────────────────────────

    def _is_blocked(self, html: str) -> bool:
        """Detect Sogou anti-spider / CAPTCHA pages."""
        markers = ["antispider", "请输入验证码", "验证码", "imgCode", "verify.css"]
        return any(m in html for m in markers) or len(html) < 200

    def _handle_block(self):
        """Escalate backoff and sleep."""
        self._backoff_level += 1
        wait = min(self.BACKOFF_BASE * self._backoff_level, self.BACKOFF_MAX)
        logger.warning(f"Blocked! Backoff level {self._backoff_level}, sleeping {wait}s...")
        time.sleep(wait)
        # Refresh session
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.5",
        })
        self._initialized = False
        self._init_session()

    def _check_and_backoff(self):
        """If we're in backoff state, ensure minimum wait between requests."""
        if self._backoff_level > 0:
            time.sleep(random.uniform(5.0, 10.0))

    def _get_with_backoff(self, url: str, max_retries: int = 3) -> requests.Response | None:
        """GET with retry on block detection."""
        for attempt in range(max_retries):
            try:
                resp = self.session.get(url, timeout=15)
                if not self._is_blocked(resp.text):
                    return resp
                logger.warning(f"Block detected in response, retry {attempt+1}/{max_retries}")
                self._handle_block()
            except requests.RequestException as e:
                logger.warning(f"Request error: {e}, retry {attempt+1}/{max_retries}")
                time.sleep(10)
        return None

    # ── Parse search result page ────────────────────────────────

    def _parse_search_results(self, html: str) -> list[WechatArticleRef]:
        """Parse Sogou search result list page. Returns refs with Sogou redirect URLs."""
        soup = BeautifulSoup(html, "lxml")
        items = soup.select("ul.news-list li")
        refs: list[WechatArticleRef] = []

        for item in items:
            title_a = item.select_one("h3 a") or item.select_one('a[data-z="art"]')
            if not title_a:
                continue

            title = title_a.get_text(strip=True)
            sogou_path = title_a.get("href", "")

            # Extract account name and other metadata
            info_el = item.select_one(".s-p") or item.select_one(".txt-box")
            info_text = info_el.get_text(" ", strip=True) if info_el else ""

            # Heuristic: first span in .s-p is usually the account name
            account_el = item.select_one(".s-p .account") or item.select_one(".wx-name")
            account = account_el.get_text(strip=True) if account_el else ""

            refs.append(WechatArticleRef(
                title=title,
                url=sogou_path,          # Will be resolved later
                account=account,
                snippet=info_text[:200],
            ))

        return refs

    # ── Resolve Sogou JS redirect → real WeChat URL ─────────────

    def _resolve_sogou_redirect(self, sogou_path: str) -> str | None:
        """
        Sogou wraps article links in a JS redirect page.
        The WeChat URL is reassembled from url += '...' fragments.
        """
        full_url = sogou_path if sogou_path.startswith("http") else urljoin(SOGOU_BASE, sogou_path)

        try:
            resp = self.session.get(full_url, timeout=10)
        except requests.RequestException:
            logger.warning(f"Failed to follow redirect: {full_url}")
            return None

        # Extract url += 'fragment' pieces from JS
        fragments = re.findall(r"url\s*\+=?\s*'([^']*)'", resp.text)
        if not fragments:
            # Try alternate pattern
            fragments = re.findall(r"url\s*\+=?\s*\"([^\"]*)\"", resp.text)

        if fragments:
            # Check if the first fragment starts a URL
            combined = "".join(fragments)
            if combined.startswith("http"):
                # Clean up: remove @ (from url.replace("@", ""))
                combined = combined.replace("@", "")
                return combined

        logger.warning(f"Could not extract WeChat URL from: {full_url}")
        return None
