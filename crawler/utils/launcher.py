"""Unified crawler launcher.

One-shot entry point for incremental crawl across all configured sources
(SCUT official sites, 教务, WeChat), followed by KB merge.

Usage::

    python -m crawler.utils.launcher       # command line
    from crawler.utils.launcher import main; main()  # programmatic
"""

import json
import time
import logging
from pathlib import Path
from datetime import datetime, timezone

from crawler.core.manifest import CrawlManifest
from crawler.sites.scut import ScutCrawler, SCUT_LIST_PAGES
from crawler.sites.jiaowu import JiaowuCrawler
from crawler.sites.wechat import WechatCrawler

logger = logging.getLogger(__name__)


def run_all_scut(manifest: CrawlManifest, delay: float = 2.0):
    """Crawl all SCUT official sites incrementally."""
    for name, list_url in SCUT_LIST_PAGES.items():
        out_dir = f"knowledgeBase/scut/{name}"
        crawler = ScutCrawler(
            output_dir=out_dir, list_url=list_url,
            source_name=name, delay=delay, manifest=manifest,
        )
        crawler.run(incremental=True)
        time.sleep(delay)


def run_jiaowu(manifest: CrawlManifest, delay: float = 2.0):
    """Crawl教务通知公告 + 新闻动态."""
    for tag, tag_name in [("6", "教务处-通知公告"), ("5", "教务处-新闻动态")]:
        crawler = JiaowuCrawler(
            output_dir=f"knowledgeBase/scut/{tag_name}",
            source_name=tag_name, tag=tag, delay=delay,
            manifest=manifest,
        )
        crawler.run(incremental=True)
        time.sleep(delay)


def run_wechat(manifest: CrawlManifest, delay: float = 6.0):
    """Crawl WeChat accounts via Sogou."""
    accounts = [
        "华南理工大学", "今日华园", "鲤工包打听", "华工后勤",
        "华南理工大学图书馆", "华南理工大学研究生会", "华南理工大学学生会",
        "华工社联", "华南理工大学招生办", "华南理工大学就业指导中心",
    ]
    for acc in accounts:
        crawler = WechatCrawler(
            output_dir="knowledgeBase/wechat", source_name=acc,
            delay=delay, manifest=manifest,
        )
        crawler.run_by_account(acc, max_pages=3)
        time.sleep(delay + 2)


def merge_to_kb():
    """Collect all meta.json → dedup → data/knowledge_base.json."""
    items: list[dict] = []
    for mp in Path("knowledgeBase").rglob("meta.json"):
        try:
            m = json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if m.get("content_length", 0) < 20:
            continue

        stype = m.get("source_type") or "official_website"
        items.append({
            "source": m.get("url", ""),
            "source_type": stype,
            "category": m.get("source", ""),
            "title": m.get("title", ""),
            "content": m.get("content", ""),
            "keywords": [],
            "collected_at": m.get("publish_date", m.get("collected_at", "")),
        })

    kb_path = Path("knowledgeBase/knowledge_base.json")
    kb = json.loads(kb_path.read_text(encoding="utf-8")) if kb_path.exists() else []

    existing = {(i["title"].strip(), i["content"].strip()[:200]) for i in kb}
    added = 0
    for item in items:
        key = (item["title"].strip(), item["content"].strip()[:200])
        if key not in existing and item["content"].strip():
            kb.append(item)
            existing.add(key)
            added += 1

    if added:
        tmp_path = kb_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(kb, ensure_ascii=False, indent=2),
                            encoding="utf-8")
        tmp_path.replace(kb_path)
    logger.info("KB: %d total (+%d new)", len(kb), added)


def main():
    from crawler.utils.logging import setup_logging
    log_file = setup_logging()
    logger.info("Crawl started — log: %s", log_file)

    manifest = CrawlManifest()
    logger.info("Manifest: %d sources known", len(manifest.sources))

    # 1. SCUT official sites
    logger.info("=== SCUT ===")
    run_all_scut(manifest, delay=2.0)

    # 2.教务
    logger.info("=== 教务 ===")
    run_jiaowu(manifest, delay=2.0)

    # 3. WeChat (uncomment when Sogou is accessible)
    # logger.info("=== WeChat ===")
    # run_wechat(manifest, delay=8.0)

    # Merge
    logger.info("=== Merge to KB ===")
    merge_to_kb()

    manifest.save()
    logger.info("Done. Manifest saved.")


if __name__ == "__main__":
    main()
