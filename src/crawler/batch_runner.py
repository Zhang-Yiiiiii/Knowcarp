"""
Batch runner: iterate over accounts + keywords, collect all WeChat articles,
deduplicate, and save to resource/.
"""

from __future__ import annotations

import json
import time
import random
import logging
from pathlib import Path
from datetime import datetime, timezone

import yaml

from src.crawler.sogou import SogouWechatSearcher
from src.crawler.wechat_collector import WechatArticleCollector, WechatArticle

logger = logging.getLogger(__name__)


class BatchCollector:
    def __init__(self, output_dir: str = "resource/wechat", delay: float = 8.0, resume: bool = True):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.delay = delay
        self.collector = WechatArticleCollector(
            output_dir=str(self.output_dir), delay=delay
        )
        self.seen_urls: set[str] = set()
        self.all_articles: list[WechatArticle] = []

        # Resume from existing data
        if resume:
            self._load_existing()

        self.stats: dict = {
            "started_at": datetime.now(timezone.utc).isoformat(),
            "accounts": {},
            "keywords": {},
            "total_articles": len(self.all_articles),
            "unique_articles": len(self.all_articles),
            "resumed": resume and len(self.all_articles) > 0,
        }

    def _load_existing(self):
        """Load previously collected articles to avoid re-fetching."""
        articles_path = self.output_dir / "all_articles.json"
        if articles_path.exists():
            try:
                with open(articles_path, "r", encoding="utf-8") as f:
                    existing = json.load(f)
                for a_data in existing:
                    url = a_data.get("url", "")
                    if url:
                        self.seen_urls.add(url)
                        self.all_articles.append(WechatArticle(
                            title=a_data.get("title", ""),
                            url=url,
                            account=a_data.get("account", ""),
                            publish_time=a_data.get("publish_time", ""),
                            content=a_data.get("content", ""),
                            content_length=a_data.get("content_length", 0),
                            keywords=a_data.get("keywords", []),
                        ))
                logger.info(f"Resumed: {len(self.all_articles)} existing articles loaded, "
                           f"{len(self.seen_urls)} URLs known")
            except Exception as e:
                logger.warning(f"Could not load existing articles: {e}")

    # ── Main entry ──────────────────────────────────────────────

    def run(self, accounts_yaml: str, keywords_yaml: str):
        account_count = self._process_accounts(accounts_yaml)
        keyword_count = self._process_keywords(keywords_yaml)
        self._finalize()
        logger.info(
            f"DONE: {account_count} accounts + {keyword_count} keywords "
            f"→ {self.stats['unique_articles']} unique articles"
        )

    # ── Account loop ────────────────────────────────────────────

    def _process_accounts(self, yaml_path: str) -> int:
        with open(yaml_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        accounts = data.get("accounts", [])

        count = 0
        for i, acct in enumerate(accounts):
            name = acct["name"]
            pages = acct.get("max_pages", 5)
            logger.info(f"[Account {i+1}/{len(accounts)}] {name} (max_pages={pages})")

            try:
                refs = self.collector.searcher.search_by_account(name, max_pages=pages)
                new = self._dedup_and_collect(refs)
                self.stats["accounts"][name] = {"found": len(refs), "new": new}
                count += 1
            except Exception as e:
                logger.error(f"Failed {name}: {e}")
                self.stats["accounts"][name] = {"error": str(e)}

            time.sleep(self.delay + random.uniform(0, 1.0))

        return count

    # ── Keyword loop ────────────────────────────────────────────

    def _process_keywords(self, yaml_path: str) -> int:
        with open(yaml_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        keywords = data.get("keywords", [])

        count = 0
        for i, kw in enumerate(keywords):
            query = kw["query"]
            pages = kw.get("max_pages", 2)
            logger.info(f"[Keyword {i+1}/{len(keywords)}] {query} (max_pages={pages})")

            try:
                refs = self.collector.searcher.search_articles(query, max_pages=pages)
                new = self._dedup_and_collect(refs)
                self.stats["keywords"][query] = {"found": len(refs), "new": new}
                count += 1
            except Exception as e:
                logger.error(f"Failed {query}: {e}")
                self.stats["keywords"][query] = {"error": str(e)}

            time.sleep(self.delay + random.uniform(0, 1.0))

        return count

    # ── Dedup + fetch ───────────────────────────────────────────

    def _dedup_and_collect(self, refs: list) -> int:
        new_refs = []
        from src.crawler.sogou import WechatArticleRef
        for r in refs:
            if not isinstance(r, WechatArticleRef):
                continue
            if r.url not in self.seen_urls:
                self.seen_urls.add(r.url)
                new_refs.append(r)

        if new_refs:
            articles = self.collector._fetch_all(new_refs)
            self.all_articles.extend(articles)

        return len(new_refs)

    # ── Finalize ────────────────────────────────────────────────

    def _finalize(self):
        # Deduplicate by URL (defensive)
        unique: dict[str, WechatArticle] = {}
        for a in self.all_articles:
            if a.url not in unique:
                unique[a.url] = a
        self.all_articles = list(unique.values())

        self.stats["unique_articles"] = len(self.all_articles)
        self.stats["finished_at"] = datetime.now(timezone.utc).isoformat()

        # Save full article dump
        articles_path = self.output_dir / "all_articles.json"
        with open(articles_path, "w", encoding="utf-8") as f:
            json.dump(
                [a.to_dict() for a in self.all_articles],
                f, ensure_ascii=False, indent=2,
            )
        logger.info(f"Articles saved: {articles_path}")

        # Save stats
        stats_path = self.output_dir / "stats.json"
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(self.stats, f, ensure_ascii=False, indent=2)
        logger.info(f"Stats saved: {stats_path}")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )
    runner = BatchCollector(output_dir="resource/wechat", delay=10.0, resume=True)
    runner.run(
        accounts_yaml="src/crawler/sources/wechat_accounts.yaml",
        keywords_yaml="src/crawler/sources/wechat_keywords.yaml",
    )
