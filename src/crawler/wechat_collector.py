"""
End-to-end WeChat article collector.

Pipeline:
  Sogou search (keyword / account) → discover article URLs
  → fetch each article → extract title + content + metadata
  → store to disk
"""

from __future__ import annotations

import json
import time
import random
import logging
from pathlib import Path
from dataclasses import dataclass, field

import requests
from bs4 import BeautifulSoup

from src.crawler.sogou import SogouWechatSearcher, WechatArticleRef

logger = logging.getLogger(__name__)


@dataclass
class WechatArticle:
    """Fully extracted WeChat article."""
    title: str
    url: str
    account: str
    publish_time: str
    content: str
    content_length: int
    keywords: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "account": self.account,
            "publish_time": self.publish_time,
            "content": self.content,
            "content_length": self.content_length,
            "keywords": self.keywords,
        }


class WechatArticleCollector:
    """
    Discover and collect WeChat articles.

    Usage:
        collector = WechatArticleCollector(output_dir="data/raw/crawled/wechat")
        articles = collector.collect_by_account("鲤工包打听", max_pages=5)
        # or
        articles = collector.collect_by_keyword("华南理工大学 食堂", max_pages=3)
    """

    def __init__(self, output_dir: str = "data/raw/crawled/wechat", delay: float = 2.0):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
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
            time.sleep(self.delay + random.uniform(0, 1.0))
        self._save(articles)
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

        soup = BeautifulSoup(resp.text, "lxml")

        # Title
        title = ""
        for sel in ["#activity-name", 'meta[property="og:title"]', "title"]:
            tag = soup.select_one(sel)
            if tag:
                title = tag.get("content", "") if tag.name == "meta" else tag.get_text(strip=True)
                if title:
                    break

        # Account name (from page, more reliable than Sogou)
        account = ref.account
        if not account:
            for sel in ["#js_name", ".rich_media_meta_nickname"]:
                tag = soup.select_one(sel)
                if tag:
                    account = tag.get_text(strip=True)
                    if account:
                        break

        # Publish time
        import re as _re
        publish_time = ""
        ct_match = _re.search(r'var\s+ct\s*=\s*"(\d+)"', resp.text)
        if ct_match:
            from datetime import datetime as _dt
            ts = int(ct_match.group(1))
            publish_time = _dt.fromtimestamp(ts).isoformat()

        # Main content
        content_div = soup.select_one("#js_content")
        content = ""
        if content_div:
            for hidden in content_div.select('[style*="display:none"], [style*="display: none"], .hidden'):
                hidden.decompose()
            content = content_div.get_text(separator="\n", strip=True)

        # Keywords from page JS
        keywords: list[str] = []
        kw_match = _re.search(r'var\s+msg_title\s*=\s*"([^"]*)"', resp.text)
        if kw_match:
            keywords.append(kw_match.group(1))

        return WechatArticle(
            title=title or ref.title,
            url=ref.url,
            account=account,
            publish_time=publish_time,
            content=content,
            content_length=len(content),
            keywords=keywords,
        )

    def _save(self, articles: list[WechatArticle]):
        path = self.output_dir / "articles.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump([a.to_dict() for a in articles], f, ensure_ascii=False, indent=2)
        logger.info(f"Saved {len(articles)} articles to {path}")
