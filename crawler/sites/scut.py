"""SCUT official site crawler.

Targets list.htm pages, discovers article detail URLs matching the CMS pattern
``/YYYY/MMDD/cXXXXaXXXXX/page.htm``, and paginates via ``/listN.htm``.

``SCUT_LIST_PAGES`` is a pre-configured dict of 26 sources across
library, graduate school, student affairs, admissions, and colleges.

Usage::

    from crawler.sites.scut import ScutCrawler, SCUT_LIST_PAGES
    c = ScutCrawler(output_dir="knowledgeBase/scut/图书馆-本馆资讯",
                    list_url="https://www.lib.scut.edu.cn/7441/list.htm",
                    source_name="图书馆-本馆资讯")
    c.run()
"""

from __future__ import annotations

import re
import time
import logging
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from crawler.core.base import BaseCrawler

logger = logging.getLogger(__name__)

ARTICLE_RE = re.compile(r"/\d{4}/\d{4}/c\d+a\d+/page\.htm")
PAGE_RE = re.compile(r"/list(\d*)\.htm")
DATE_RE = re.compile(
    r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?|(\d{2})[-/](\d{2})"
)


class ScutCrawler(BaseCrawler):
    """Crawler for SCUT CMS sites with list→detail article pattern.

    Usage:
        crawler = ScutCrawler(
            output_dir="knowledgeBase/scut/图书馆-本馆资讯",
            list_url="https://www.lib.scut.edu.cn/7441/list.htm",
            source_name="图书馆-本馆资讯",
        )
        crawler.run()
    """

    def __init__(self, output_dir: str, list_url: str = "", source_name: str = "",
                 delay: float = 2.0, max_pages: int = 0, manifest=None, stop_event=None):
        super().__init__(output_dir, delay, source_name, manifest=manifest, stop_event=stop_event)
        self.list_url = list_url
        self.max_pages = max_pages

    # ── Discover: list pages → article URLs ─────────────────────

    def discover(self) -> list[dict]:
        all_refs: list[dict] = []
        base_path = self.list_url.rstrip("list.htm").rstrip("/")

        html = self._fetch(self.list_url)
        if not html:
            return []
        soup = BeautifulSoup(html, "lxml")

        total_pages = self._get_total_pages(soup)
        pages_to_fetch = total_pages if self.max_pages <= 0 else min(total_pages, self.max_pages)
        logger.info("[%s] %d pages", self.source_name, pages_to_fetch)

        for page in range(1, pages_to_fetch + 1):
            if page == 1:
                page_html = html
            else:
                page_url = f"{base_path}list{page}.htm"
                page_html = self._fetch(page_url)
                if not page_html:
                    continue
                time.sleep(self.delay)

            refs = self._extract_article_refs(page_html, self.list_url)
            all_refs.extend(refs)
            logger.info("[%s] page %d/%d: %d articles",
                       self.source_name, page, pages_to_fetch, len(refs))

        return all_refs

    def _get_total_pages(self, soup: BeautifulSoup) -> int:
        for a in soup.select("a[href]"):
            if a.get_text(strip=True) == "尾页":
                m = PAGE_RE.search(a.get("href", ""))
                if m and m.group(1).isdigit():
                    return int(m.group(1))
        return 1

    def _extract_article_refs(self, html: str, base_url: str) -> list[dict]:
        soup = BeautifulSoup(html, "lxml")
        refs = []
        for a in soup.select("a[href]"):
            href = a.get("href", "").strip()
            text = a.get_text(strip=True)
            if ARTICLE_RE.search(href) and text:
                date = self._extract_date_near(a)
                refs.append({
                    "url": urljoin(base_url, href),
                    "title": text,
                    "date": date,
                })
        return refs

    @staticmethod
    def _extract_date_near(a_tag) -> str:
        """Try to extract a date from elements near the anchor tag."""
        parent_li = a_tag.find_parent("li") or a_tag.find_parent("tr")
        if parent_li:
            text = parent_li.get_text(separator=" ", strip=True)
            m = DATE_RE.search(text)
            if m and m.group(1):
                return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        prev = a_tag.previous_sibling
        if prev:
            t = prev.get_text(strip=True) if hasattr(prev, "get_text") else str(prev).strip()
            m = DATE_RE.search(t)
            if m and m.group(1):
                return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        return ""

    # ── Extract: article page → title + content ─────────────────

    def _extract_title(self, soup: BeautifulSoup) -> str:
        for sel in [".artTitle", "h3", "h2", "h1"]:
            el = soup.select_one(sel)
            if el:
                t = el.get_text(strip=True)
                if len(t) > 3:
                    return t
        return ""

    def _extract_content(self, soup: BeautifulSoup) -> str:
        for sel in [".wp_articlecontent", ".article-content", ".content"]:
            el = soup.select_one(sel)
            if el:
                return el.get_text(separator="\n", strip=True)
        return ""


# ── Pre-configured SCUT list pages ──────────────────────────────

SCUT_LIST_PAGES: dict[str, str] = {
    "图书馆-本馆资讯": "https://www.lib.scut.edu.cn/7441/list.htm",
    "图书馆-资源动态": "https://www.lib.scut.edu.cn/7439/list.htm",
    "图书馆-讲座活动": "https://www.lib.scut.edu.cn/7440/list.htm",
    "图书馆-借阅规则": "https://www.lib.scut.edu.cn/jygz/list.htm",
    "图书馆-办证指南": "https://www.lib.scut.edu.cn/bzzn/list.htm",
    "研究生院-通知公告": "https://www2.scut.edu.cn/graduate/14562/list.htm",
    "研究生院-新闻动态": "https://www2.scut.edu.cn/graduate/14563/list.htm",
    "研究生院-答辩公告": "https://www2.scut.edu.cn/graduate/dbgg/list.htm",
    "校团委-通知公告": "https://www2.scut.edu.cn/youth/tzgg/list.htm",
    "校团委-工作动态": "https://www2.scut.edu.cn/youth/10986/list.htm",
    "学生工作部-宿舍服务": "https://www2.scut.edu.cn/student/ssfw/list.htm",
    "学生工作部-办事指南": "https://www2.scut.edu.cn/student/bszn/list.htm",
    "学生工作部-奖贷科": "https://www2.scut.edu.cn/student/jdk/list.htm",
    "学生工作部-就业管理科": "https://www2.scut.edu.cn/student/jyglk/list.htm",
    "学生工作部-心理咨询": "https://www2.scut.edu.cn/student/xlzx/list.htm",
    "学生工作部-学风建设": "https://www2.scut.edu.cn/student/xfjs/list.htm",
    "招生办-高校专项": "https://admission.scut.edu.cn/gxzx/list.htm",
    "招生办-外语保送生": "https://admission.scut.edu.cn/wybss/list.htm",
    # ── 学院官网 ──
    "软件学院-学院新闻": "https://www2.scut.edu.cn/sse/17493/list.htm",
    "软件学院-通知公告": "https://www2.scut.edu.cn/sse/17496/list.htm",
    "软件学院-竞赛通知": "https://www2.scut.edu.cn/sse/16845/list.htm",
    "计算机学院-学工动态": "https://www2.scut.edu.cn/cs/22308/list.htm",
    "计算机学院-事务公开": "https://www2.scut.edu.cn/cs/22328/list.htm",
    "计算机学院-学术预告": "https://www2.scut.edu.cn/cs/22334/list.htm",
    "法学院-通知公告": "https://www2.scut.edu.cn/law/12540/list.htm",
    "法学院-工作动态": "https://www2.scut.edu.cn/law/12593/list.htm",
}
