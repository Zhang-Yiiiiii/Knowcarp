"""
End-to-end WeChat article collector.

Pipeline:
  Sogou search (keyword / account) → discover article URLs
  → fetch each article → extract rich metadata + raw HTML
  → store per-article files + aggregate JSON

Output structure:
  resource/wechat/
  ├── all_articles.json        # aggregate (no raw HTML, for quick load)
  ├── pages/
  │   ├── <id>/
  │   │   ├── raw.html         # original HTML
  │   │   ├── extracted.txt    # cleaned text
  │   │   └── meta.json        # full metadata
  │   └── ...
  └── stats.json
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import random
import logging
from pathlib import Path
from dataclasses import dataclass, field
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

from src.crawler.sogou import SogouWechatSearcher, WechatArticleRef

logger = logging.getLogger(__name__)


@dataclass
class WechatArticle:
    """Fully extracted WeChat article with rich metadata."""
    title: str
    url: str
    account: str
    publish_time: str
    content: str
    content_length: int
    keywords: list[str] = field(default_factory=list)
    images: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    html_raw: str = ""
    fetched_at: str = ""
    source_account_id: str = ""      # gh_xxx
    msg_index: int = 0

    @property
    def page_id(self) -> str:
        h = hashlib.sha256(self.url.encode()).hexdigest()[:12]
        return f"{h}"

    def to_dict(self, include_html: bool = False) -> dict:
        d = {
            "title": self.title,
            "url": self.url,
            "account": self.account,
            "publish_time": self.publish_time,
            "content": self.content,
            "content_length": self.content_length,
            "keywords": self.keywords,
            "images": self.images,
            "links": self.links,
            "fetched_at": self.fetched_at,
            "source_account_id": self.source_account_id,
            "msg_index": self.msg_index,
        }
        if include_html:
            d["html_raw"] = self.html_raw
        return d


class WechatArticleCollector:
    """
    Discover and collect WeChat articles.

    Usage:
        collector = WechatArticleCollector(output_dir="resource/wechat")
        articles = collector.collect_by_account("鲤工包打听", max_pages=5)
        articles = collector.collect_by_keyword("华南理工大学 食堂", max_pages=3)
    """

    def __init__(self, output_dir: str = "resource/wechat", delay: float = 8.0):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.pages_dir = self.output_dir / "pages"
        self.pages_dir.mkdir(parents=True, exist_ok=True)
        self.delay = delay
        self.searcher = SogouWechatSearcher(delay=delay)
        self.fetch_session = requests.Session()
        self.fetch_session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "zh-CN,zh;q=0.9",
        })

    # ── Public API ──────────────────────────────────────────────

    def collect_by_account(self, account_name: str, max_pages: int = 10) -> list[WechatArticle]:
        """Discover and collect all articles from a specific account."""
        refs = self.searcher.search_by_account(account_name, max_pages=max_pages)
        return self._fetch_all(refs)

    def collect_by_keyword(self, keyword: str, max_pages: int = 5) -> list[WechatArticle]:
        """Discover and collect articles matching a keyword."""
        refs = self.searcher.search_articles(keyword, max_pages=max_pages)
        return self._fetch_all(refs)

    # ── Batch fetch ─────────────────────────────────────────────

    def _fetch_all(self, refs: list[WechatArticleRef]) -> list[WechatArticle]:
        articles: list[WechatArticle] = []
        for i, ref in enumerate(refs):
            logger.info(f"Fetching [{i+1}/{len(refs)}]: {ref.title[:50]}")
            article = self._fetch_one(ref)
            if article:
                articles.append(article)
                self._save_one(article)
            time.sleep(self.delay + random.uniform(0, 3.0))
        return articles

    def _fetch_one(self, ref: WechatArticleRef) -> WechatArticle | None:
        try:
            resp = self.fetch_session.get(ref.url, timeout=20)
            if resp.status_code != 200:
                logger.warning(f"HTTP {resp.status_code} for {ref.url}")
                return None
        except requests.RequestException as e:
            logger.warning(f"Request failed for {ref.url}: {e}")
            return None

        html = resp.text
        soup = BeautifulSoup(html, "lxml")

        # ── Title ──
        title = ""
        for sel in ["#activity-name", 'meta[property="og:title"]', "title"]:
            tag = soup.select_one(sel)
            if tag:
                title = tag.get("content", "") if tag.name == "meta" else tag.get_text(strip=True)
                if title:
                    break

        # ── Account ──
        account = ref.account
        if not account:
            for sel in ["#js_name", ".rich_media_meta_nickname"]:
                tag = soup.select_one(sel)
                if tag:
                    account = tag.get_text(strip=True)
                    if account:
                        break

        # ── Publish time ──
        publish_time = ""
        ct_match = re.search(r'var\s+ct\s*=\s*"(\d+)"', html)
        if ct_match:
            ts = int(ct_match.group(1))
            publish_time = datetime.fromtimestamp(ts).isoformat()

        # ── Source account ID ──
        source_id = ""
        uid_match = re.search(r'var\s+user_name\s*=\s*"([^"]*)"', html)
        if uid_match:
            source_id = uid_match.group(1)

        # ── Main content ──
        content_div = soup.select_one("#js_content")
        content = ""
        images: list[str] = []
        links: list[str] = []
        if content_div:
            # Remove hidden nodes
            for hidden in content_div.select('[style*="display:none"], [style*="display: none"], .hidden'):
                hidden.decompose()
            content = content_div.get_text(separator="\n", strip=True)
            # Extract images
            for img in content_div.select("img[data-src], img[src]"):
                src = img.get("data-src") or img.get("src") or ""
                if src and src.startswith("http"):
                    images.append(src)
            # Extract links within content
            for a in content_div.select("a[href]"):
                href = a.get("href", "")
                if href and href.startswith("http"):
                    links.append(href)

        # ── Keywords ──
        keywords: list[str] = []
        kw_match = re.search(r'var\s+msg_title\s*=\s*"([^"]*)"', html)
        if kw_match:
            keywords.append(kw_match.group(1))
        # Add account name as keyword
        if account:
            keywords.append(account)

        # ── Message index ──
        msg_idx = 0
        idx_match = re.search(r'var\s+msg_daily_idx\s*=\s*"(\d+)"', html)
        if idx_match:
            msg_idx = int(idx_match.group(1))

        return WechatArticle(
            title=title or ref.title,
            url=ref.url,
            account=account,
            publish_time=publish_time,
            content=content,
            content_length=len(content),
            keywords=keywords,
            images=images,
            links=links,
            html_raw=html,
            fetched_at=datetime.now(timezone.utc).isoformat(),
            source_account_id=source_id,
            msg_index=msg_idx,
        )

    # ── Per-article storage ─────────────────────────────────────

    def _save_one(self, article: WechatArticle):
        page_dir = self.pages_dir / article.page_id
        page_dir.mkdir(parents=True, exist_ok=True)

        # Raw HTML
        (page_dir / "raw.html").write_text(article.html_raw, encoding="utf-8")

        # Extracted text
        (page_dir / "extracted.txt").write_text(article.content, encoding="utf-8")

        # Metadata (without raw HTML to keep it small)
        (page_dir / "meta.json").write_text(
            json.dumps(article.to_dict(include_html=False), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
