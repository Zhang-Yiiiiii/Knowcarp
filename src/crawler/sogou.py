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

    def __init__(self, delay: float = 2.0, max_pages: int = 20):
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

            resp = self.session.get(url, timeout=15)
            if resp.status_code != 200:
                logger.warning(f"Page {page} returned {resp.status_code}")
                break

            page_refs = self._parse_search_results(resp.text)
            if not page_refs:
                logger.info(f"No more results on page {page}, stopping.")
                break

            # Resolve each Sogou redirect → real WeChat URL
            for ref in page_refs:
                real_url = self._resolve_sogou_redirect(ref.url)
                if real_url:
                    ref.url = real_url
                    all_refs.append(ref)
                time.sleep(random.uniform(0.3, 0.8))

            logger.info(f"Page {page}: collected {len(page_refs)} refs (total {len(all_refs)})")
            time.sleep(self.delay + random.uniform(0, 1.5))

        return all_refs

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
