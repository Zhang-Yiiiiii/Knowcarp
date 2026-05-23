"""KnowCarp Crawler — campus data collection framework.

Usage:
    from crawler import ScutCrawler, CrawlManifest

    manifest = CrawlManifest()
    crawler = ScutCrawler(output_dir="knowledgeBase/scut/test",
                          list_url="https://...",
                          source_name="test", manifest=manifest)
    crawler.run()

One-liner:
    python -m crawler.utils.launcher
"""

from crawler.core.base import BaseCrawler
from crawler.core.manifest import CrawlManifest
from crawler.sites.scut import ScutCrawler, SCUT_LIST_PAGES
from crawler.sites.jiaowu import JiaowuCrawler
from crawler.sites.wechat import WechatCrawler
from crawler.sites.tieba import TiebaCrawler
