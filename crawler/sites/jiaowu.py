"""教务处 (Undergraduate School) crawler.

Extends ``ScutCrawler``, overriding ``discover()`` to call a JSON AJAX API
instead of scraping HTML list pages, and ``_extract_content()`` to use the
``.content`` selector. The site uses a Java CMS with ``.do`` endpoints.

Args:
    tag: ``"6"`` for 通知公告, ``"5"`` for 新闻动态.

Usage::

    from crawler.sites.jiaowu import JiaowuCrawler
    c = JiaowuCrawler(output_dir="knowledgeBase/scut/教务处-通知公告",
                      source_name="教务处-通知公告", tag="6")
    c.run()
"""

from __future__ import annotations

import json
import time
import logging

from bs4 import BeautifulSoup

from crawler.sites.scut import ScutCrawler

logger = logging.getLogger(__name__)

INDEX_URL = "https://jw.scut.edu.cn/zhinan/cms/index.do"
API_URL = "https://jw.scut.edu.cn/zhinan/cms/article/v2/findInformNotice.do"
DETAIL_BASE = "https://jw.scut.edu.cn/zhinan/cms/article/view.do?type=posts&id="


class JiaowuCrawler(ScutCrawler):
    """教务处 (本科生院) crawler.

    Overrides discover() to use the AJAX JSON API instead of HTML list pages.
    Overrides _extract_content() to use the .content selector.

    Usage:
        crawler = JiaowuCrawler(
            output_dir="knowledgeBase/scut/教务处-通知公告",
            source_name="教务处-通知公告",
            tag="6",  # 6=通知公告
            max_pages=50,
        )
        crawler.run()
    """

    def __init__(self, output_dir: str, source_name: str,
                 tag: str = "6", max_pages: int = 0, delay: float = 2.0, manifest=None,
                 stop_event=None):
        super().__init__(output_dir, source_name=source_name, delay=delay,
                         max_pages=max_pages, manifest=manifest, stop_event=stop_event)
        self.tag = tag

    # ── Override: AJAX API discovery ────────────────────────────

    def discover(self) -> list[dict]:
        """Call the AJAX JSON API to get article IDs, then build detail URLs."""
        # Init session with a page visit (required by WAF)
        self._fetch(INDEX_URL)
        time.sleep(1)

        all_refs: list[dict] = []

        # Get page 1 to see total
        result = self._call_api(1)
        if not result:
            return []
        total = result.get("total", 0)
        total_pages = min(
            (total + 14) // 15,
            self.max_pages if self.max_pages > 0 else 999,
        )
        logger.info("[%s] total=%d, pages=%d", self.source_name, total, total_pages)

        for a in result["list"]:
            all_refs.append({
                "url": DETAIL_BASE + a["id"],
                "title": a["title"],
                "date": a.get("createTime", ""),
            })

        for page in range(2, total_pages + 1):
            self._rate_limit()
            result = self._call_api(page)
            if not result:
                logger.warning("[%s] API page %d failed", self.source_name, page)
                continue
            for a in result["list"]:
                all_refs.append({
                    "url": DETAIL_BASE + a["id"],
                    "title": a["title"],
                    "date": a.get("createTime", ""),
                })
            logger.info("[%s] page %d/%d: %d refs",
                       self.source_name, page, total_pages, len(all_refs))

        return all_refs

    def _call_api(self, page: int) -> dict | None:
        headers = {
            "Referer": "https://jw.scut.edu.cn/zhinan/cms/toPosts.do?category=0",
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        }
        data = f"category=0&tag={self.tag}&pageNum={page}&pageSize=15&keyword="
        for attempt in range(3):
            try:
                resp = self.session.post(API_URL, data=data, headers=headers,
                                         timeout=15)
                if resp.status_code == 200 and resp.text.strip():
                    return json.loads(resp.text)
                if resp.status_code == 403:
                    self._fetch(INDEX_URL)
                    time.sleep(2)
                else:
                    logger.warning("[%s] API page %d HTTP %d (attempt %d)",
                                   self.source_name, page, resp.status_code, attempt + 1)
            except Exception as e:
                logger.warning("[%s] API page %d error: %s (attempt %d)",
                               self.source_name, page, e, attempt + 1)
            if attempt < 2:
                time.sleep(2 ** attempt)
        return None

    # ── Override: content selector ──────────────────────────────

    def _extract_content(self, soup: BeautifulSoup) -> str:
        el = soup.select_one(".content")
        return el.get_text(separator="\n", strip=True) if el else ""
