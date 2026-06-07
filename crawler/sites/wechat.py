"""WeChat article crawler.

Discover article URLs via Sogou WeChat Search, then fetch full content from
``mp.weixin.qq.com``. Supports ``run_by_account(name)`` and
``run_by_keyword(keyword)``. Sogou wraps article URLs in JS redirect pages
(resolved by internal ``_SogouSearcher``). Sogou anti-spider is aggressive —
use delays >= 6 seconds.

Usage::

    from crawler.sites.wechat import WechatCrawler
    c = WechatCrawler(output_dir="knowledgeBase/wechat", delay=8.0)
    c.run_by_account("鲤工包打听", max_pages=3)
"""

from __future__ import annotations

import re
import time
import random
import logging
from urllib.parse import urljoin, quote

import requests
from bs4 import BeautifulSoup

from crawler.core.base import BaseCrawler

logger = logging.getLogger(__name__)

SOGOU_BASE = "https://weixin.sogou.com"
SEARCH_URL = SOGOU_BASE + "/weixin?type=2&query={}&ie=utf8"


class WechatCrawler(BaseCrawler):
    """Discover articles via Sogou WeChat search, fetch from mp.weixin.qq.com.

    Usage:
        crawler = WechatCrawler(
            output_dir="knowledgeBase/wechat",
            source_name="鲤工包打听",
        )
        crawler.run_by_account("鲤工包打听", max_pages=3)
        # or
        crawler.run_by_keyword("华南理工大学 食堂", max_pages=2)
    """

    source_type = "wechat"

    def __init__(self, output_dir: str = "knowledgeBase/wechat", source_name: str = "",
                 delay: float = 6.0, manifest=None, stop_event=None):
        super().__init__(output_dir, delay, source_name, manifest=manifest,
                         stop_event=stop_event)
        self.searcher = _SogouSearcher(delay=delay)

    # ── Public API ──────────────────────────────────────────────

    def run_by_account(self, account_name: str, max_pages: int = 3):
        self.source_name = account_name
        refs = self.searcher.search(account_name, max_pages)
        self._fetch_refs(refs)

    def run_by_keyword(self, keyword: str, max_pages: int = 2):
        self.source_name = keyword
        refs = self.searcher.search(keyword, max_pages)
        self._fetch_refs(refs)

    def run(self, incremental: bool = True):
        """Not supported — use run_by_account() or run_by_keyword()."""
        raise NotImplementedError(
            "WechatCrawler does not support run(); "
            "use run_by_account(name) or run_by_keyword(keyword) instead"
        )

    # ── Internal ────────────────────────────────────────────────

    def _fetch_refs(self, refs: list[dict]):
        logger.info("[%s] %d articles to fetch", self.source_name, len(refs))
        count = 0
        new_urls: list[str] = []
        newest_id = ""
        last_date = ""
        for i, ref in enumerate(refs):
            if self.stop_event and self.stop_event.is_set():
                logger.info("[%s] Stop requested, breaking at %d/%d",
                           self.source_name, i + 1, len(refs))
                break
            url = ref["url"]
            if url in self.seen_urls or not url.startswith("http"):
                continue
            self.seen_urls.add(url)
            new_urls.append(url)

            self._rate_limit()
            html = self._fetch(url)
            if not html:
                continue

            try:
                title, content = self.extract(html, url)
            except Exception:
                continue

            if not newest_id:
                newest_id = url
            if ref.get("date") and not last_date:
                last_date = ref["date"]

            account = self._extract_account(html) or ref.get("account", "")
            self._save(url, ref.get("title", title), ref.get("date", ""),
                       title, content, html)
            count += 1
            if count % 10 == 0:
                logger.info("[%s] %d/%d", self.source_name, count, len(refs))

        if self.manifest and new_urls:
            self.manifest.update(self.source_name, new_urls, newest_id, last_date)

        logger.info("[%s] DONE: %d new articles", self.source_name, count)

    def discover(self) -> list[dict]:
        return []  # Not used; discovery happens in run_by_*

    # ── Extract ─────────────────────────────────────────────────

    def _extract_title(self, soup: BeautifulSoup) -> str:
        for sel in ["#activity-name", 'meta[property="og:title"]']:
            el = soup.select_one(sel)
            if el:
                return el.get("content", "") if el.name == "meta" else el.get_text(strip=True)
        return ""

    def _extract_content(self, soup: BeautifulSoup) -> str:
        el = soup.select_one("#js_content")
        if not el:
            return ""
        for hidden in el.select('[style*="display:none"], [style*="display: none"], .hidden'):
            hidden.decompose()
        return el.get_text(separator="\n", strip=True)

    @staticmethod
    def _extract_account(html: str) -> str:
        m = re.search(r'var\s+user_name\s*=\s*"([^"]*)"', html)
        if m:
            return m.group(1)
        try:
            soup = BeautifulSoup(html, "lxml")
        except Exception:
            soup = BeautifulSoup(html, "html.parser")
        el = soup.select_one("#js_name")
        return el.get_text(strip=True) if el else ""

    # extract() is inherited from BaseCrawler — it calls our overridden
    # _extract_title / _extract_content with lxml→html.parser fallback.


# ── Sogou Search helper ─────────────────────────────────────────

class _SogouSearcher:
    """Low-level Sogou WeChat search. Handles pagination and JS redirects."""

    def __init__(self, delay: float = 6.0):
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "zh-CN,zh;q=0.9",
        })

    def search(self, query: str, max_pages: int = 3) -> list[dict]:
        try:
            self.session.get(SOGOU_BASE, timeout=10)
        except requests.RequestException:
            logger.warning("Sogou: failed to init session (base page unreachable)")
        all_refs: list[dict] = []

        for page in range(1, max_pages + 1):
            url = SEARCH_URL.format(quote(query)) + f"&page={page}"
            try:
                resp = self.session.get(url, timeout=15)
            except requests.RequestException:
                continue

            if resp.apparent_encoding:
                resp.encoding = resp.apparent_encoding
            elif not resp.encoding or resp.encoding.lower() == "iso-8859-1":
                resp.encoding = "utf-8"

            if "antispider" in resp.text or len(resp.text) < 500:
                logger.warning("Sogou block detected, backing off")
                time.sleep(60)
                continue

            try:
                soup = BeautifulSoup(resp.text, "lxml")
            except Exception:
                soup = BeautifulSoup(resp.text, "html.parser")
            items = soup.select("ul.news-list li")
            if not items:
                break

            page_refs = 0
            for item in items:
                a = item.select_one("h3 a") or item.select_one('a[data-z="art"]')
                if not a:
                    continue
                title = a.get_text(strip=True)
                sogou_path = a.get("href", "")
                if not sogou_path:
                    continue

                wx_url = self._resolve_redirect(sogou_path)
                if wx_url:
                    all_refs.append({"url": wx_url, "title": title, "date": "", "account": ""})
                    page_refs += 1
                time.sleep(random.uniform(1, 2))

            logger.info("  Sogou page %d: %d resolved", page, page_refs)
            time.sleep(self.delay + random.uniform(0, 4))

        return all_refs

    def _resolve_redirect(self, sogou_path: str) -> str:
        full = sogou_path if sogou_path.startswith("http") else urljoin(SOGOU_BASE, sogou_path)
        try:
            resp = self.session.get(full, timeout=10)
            if resp.apparent_encoding:
                resp.encoding = resp.apparent_encoding
            fragments = re.findall(r"url\s*\+=?\s*'([^']*)'", resp.text)
            if fragments:
                return "".join(fragments).replace("@", "")
        except requests.RequestException:
            pass
        return ""
