"""Baidu Tieba crawler.

Uses Playwright for desktop tab pages (JS-rendered) to discover threads,
then fetches thread content via mobile pages (server-rendered, no JS required).
Requires valid Baidu cookies (``TIEBA_SID``, ``TIEBAUID``, etc.) to bypass
security verification. Tabs are auto-discovered from the forum page.

Usage::

    from crawler.sites.tieba import TiebaCrawler
    c = TiebaCrawler(output_dir="knowledgeBase/tieba",
                     tieba_name="华南理工大学", pages_per_tab=3)
    c.run()
"""

from __future__ import annotations

import re
import time
import random
import logging
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

from crawler.core.base import BaseCrawler

logger = logging.getLogger(__name__)

DESKTOP_TAB_URL = "https://tieba.baidu.com/f?kw={}&tab={}&pn={}"
MOBILE_DETAIL_URL = "https://tieba.baidu.com/mo/q/m?kz={}"

DEFAULT_COOKIES = {
    "BAIDUID_BFESS": "EAA3271DB13DAF92FE094AC4DAFB2932:FG=1",
    "TIEBAUID": "cb23caae14130a0d384a57f1",
    "TIEBA_SID": "H4sIAAAAAAAAA9MFAPiz3ZcBAAAA",
    "TIEBA_NEW_PC": "1",
}

# Known tabs for 华南理工大学吧
KNOWN_TABS = {
    "华工吧-热门": 1,
    "华工吧-精华": 301,
    "华工吧-最新": 503,
    "华工吧-吧友互助": 2117902,
    "华工吧-爆料校园": 1046554,
    "华工吧-报考咨询": 1045405,
}


class TiebaCrawler(BaseCrawler):
    """Crawl Baidu Tieba by tab, using Playwright for list pages."""

    source_type = "tieba"

    def __init__(self, output_dir: str, tieba_name: str,
                 tabs: dict[str, int] | None = None,
                 pages_per_tab: int = 5, delay: float = 2.0,
                 cookies: dict | None = None, manifest=None, stop_event=None):
        super().__init__(output_dir, delay, tieba_name, manifest=manifest,
                         stop_event=stop_event)
        self.tieba_name = tieba_name
        self.tabs = tabs or KNOWN_TABS
        self.pages_per_tab = pages_per_tab

        # Mobile session
        for k, v in (cookies or DEFAULT_COOKIES).items():
            self.session.cookies.set(k, v, domain=".baidu.com")

        self._pw = None
        self._browser = None
        self._page = None

    # ── Playwright lifecycle ─────────────────────────────────────

    def _init_browser(self):
        from playwright.sync_api import sync_playwright
        import playwright_stealth
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        ctx = self._browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
            locale="zh-CN",
        )
        ctx.add_cookies([
            {"name": "BAIDUID_BFESS", "value": "EAA3271DB13DAF92FE094AC4DAFB2932:FG=1", "domain": ".baidu.com", "path": "/"},
            {"name": "TIEBAUID", "value": "cb23caae14130a0d384a57f1", "domain": ".tieba.baidu.com", "path": "/"},
            {"name": "TIEBA_SID", "value": "H4sIAAAAAAAAA9MFAPiz3ZcBAAAA", "domain": ".tieba.baidu.com", "path": "/"},
            {"name": "TIEBA_NEW_PC", "value": "1", "domain": ".tieba.baidu.com", "path": "/"},
        ])
        self._page = ctx.new_page()
        playwright_stealth.Stealth().apply_stealth_sync(self._page)

    def _close_browser(self):
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()

    # ── Discover per tab ─────────────────────────────────────────

    def discover(self) -> list[dict]:
        self._init_browser()
        all_refs: list[dict] = []

        try:
            # Dynamically discover all tabs from the page
            tabs = self._discover_tabs()
            if not tabs:
                # Fallback to pre-configured
                tabs = self.tabs

            for tab_name, tab_id in tabs.items():
                logger.info("Tab: %s (id=%s)", tab_name, tab_id)
                tab_refs = self._discover_tab(tab_name, tab_id)
                all_refs.extend(tab_refs)
        finally:
            self._close_browser()

        # Dedup
        seen = set()
        unique = []
        for r in all_refs:
            if r["url"] not in seen:
                seen.add(r["url"])
                unique.append(r)
        return unique

    def _discover_tabs(self) -> dict[str, int]:
        """Find all tab links on the forum page."""
        url = "https://tieba.baidu.com/f?kw={}".format(quote(self.tieba_name))
        self._page.goto(url, wait_until="networkidle", timeout=20000)
        self._page.wait_for_timeout(2000)
        html = self._page.content()

        soup = BeautifulSoup(html, "lxml")
        tabs: dict[str, int] = {}
        for a in soup.select("a[href]"):
            href = a.get("href", "")
            text = a.get_text(strip=True)
            m = re.search(r"tab=(\d+)", href)
            if m and text and len(text) <= 10 and text not in ("首页",):
                tab_id = int(m.group(1))
                if tab_id not in tabs:
                    tabs[text] = tab_id
        logger.info("Discovered %d tabs: %s", len(tabs), list(tabs.keys()))
        return tabs

    def _discover_tab(self, tab_name: str, tab_id: int) -> list[dict]:
        refs: list[dict] = []
        for pn in range(self.pages_per_tab):
            url = DESKTOP_TAB_URL.format(quote(self.tieba_name), tab_id, pn * 50)

            page_refs = 0
            for attempt in range(2):
                try:
                    self._page.goto(url, wait_until="networkidle", timeout=30000)
                    # Wait for thread links to appear
                    try:
                        self._page.wait_for_selector('a[href*=\"/p/\"]', timeout=10000)
                    except Exception:
                        pass
                    self._page.wait_for_timeout(2000)
                    html = self._page.content()
                except Exception as e:
                    logger.warning("  Page %d attempt %d error: %s", pn+1, attempt+1, e)
                    continue

                soup = BeautifulSoup(html, "lxml")
                for a in soup.select("a[href]"):
                    href = a.get("href", "")
                    text = a.get_text(strip=True)
                    m = re.search(r"/p/(\d+)", href)
                    if m and len(text) > 2:
                        pid = m.group(1)
                        refs.append({"url": MOBILE_DETAIL_URL.format(pid),
                                     "title": text, "date": "",
                                     "tab": tab_name})
                        page_refs += 1

                if page_refs > 0:
                    break
                logger.warning("  %s page %d attempt %d: 0 threads, retry",
                              tab_name, pn+1, attempt+1)
                time.sleep(3)

            logger.info("  %s page %d: %d threads", tab_name, pn + 1, page_refs)
            if page_refs == 0:
                break
            time.sleep(self.delay + random.uniform(0, 1))

        return refs

    # ── Override run() to save per-tab ────────────────────────────

    def run(self, incremental: bool = True):
        self._init_browser()
        _base_dir = self.output_dir  # Keep original
        total_new = 0
        try:
            tabs = self._discover_tabs()
            if not tabs:
                tabs = self.tabs

            for tab_name, tab_id in tabs.items():
                if self.stop_event and self.stop_event.is_set():
                    logger.info("[%s] Stop requested before tab %s",
                               self.tieba_name, tab_name)
                    break

                self.source_name = tab_name
                self.output_dir = _base_dir / tab_name

                logger.info("[%s] Tab: %s (id=%s)", self.tieba_name, tab_name, tab_id)
                refs = self._discover_tab(tab_name, tab_id)

                seen = set()
                unique = []
                for r in refs:
                    if r["url"] not in seen and r["url"] not in self.seen_urls:
                        seen.add(r["url"])
                        self.seen_urls.add(r["url"])
                        unique.append(r)

                logger.info("[%s] %d new articles", tab_name, len(unique))

                new_urls: list[str] = []
                count = 0
                for i, ref in enumerate(unique):
                    if self.stop_event and self.stop_event.is_set():
                        logger.info("[%s] Stop requested at %d/%d",
                                   tab_name, i + 1, len(unique))
                        break
                    url = ref["url"]
                    self._rate_limit()
                    html = self._fetch(url)
                    if not html:
                        continue
                    try:
                        title, content = self.extract(html, url)
                    except Exception:
                        continue
                    self._save(url, ref.get("title", ""), ref.get("date", ""),
                               title or ref.get("title", ""), content, html)
                    new_urls.append(url)
                    count += 1
                    if count % 10 == 0:
                        logger.info("[%s] %d/%d", tab_name, count, len(unique))

                if self.manifest and new_urls:
                    new_id = new_urls[0] if new_urls else ""
                    self.manifest.update(tab_name, new_urls, new_id, "")

                total_new += count
                logger.info("[%s] DONE: %d articles", tab_name, count)
        finally:
            self._close_browser()

        logger.info("[%s] ALL DONE: %d total new articles", self.tieba_name, total_new)

    # ── Fetch: use mobile for detail (Playwright not needed) ─────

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
                logger.warning("Tieba fetch %d on %s, attempt %d",
                               resp.status_code, url[:80], attempt + 1)
                time.sleep(2 ** attempt)
            except requests.RequestException as e:
                logger.warning("Tieba fetch error: %s (attempt %d)", e, attempt + 1)
                time.sleep(2 ** attempt)
        return None

    # ── Extract ─────────────────────────────────────────────────

    def _extract_title(self, soup: BeautifulSoup) -> str:
        return ""  # Use ref title from thread list, which is cleaner

    def _extract_content(self, soup: BeautifulSoup) -> str:
        """Extract only top-level posts, strip UI noise."""
        posts: list[str] = []
        seen_texts: set[str] = set()

        for el in soup.select("li.j_post_l"):
            # Get raw text
            raw = el.get_text(separator=" ", strip=True)

            # Skip duplicates from nested structures
            key = raw[:80]
            if key in seen_texts:
                continue
            seen_texts.add(key)

            # Clean UI noise
            cleaned = re.sub(r"\s*操作\s*收藏\s*回复\s*举报\s*", " ", raw)
            cleaned = re.sub(r"\s*只看楼主\s*", " ", cleaned)
            cleaned = re.sub(r"\s*\d+楼\s*", " ", cleaned)
            cleaned = re.sub(r"\s+", " ", cleaned).strip()

            if len(cleaned) > 10:
                posts.append(cleaned)

        return "\n\n---\n\n".join(posts) if posts else soup.get_text(separator="\n", strip=True)[:3000]
