import logging
import time
from pathlib import Path

from src.crawler.config import CrawlConfig
from src.crawler.fetcher import Fetcher
from src.crawler.extractor import ContentExtractor
from src.crawler.scheduler import URLScheduler
from src.crawler.storage import RawStorage

logger = logging.getLogger(__name__)


class CrawlerEngine:
    """Orchestrates the full crawl pipeline for a named data source."""

    def __init__(self, source_name: str):
        config_path = Path(f"src/crawler/sources/{source_name}.yaml")
        if not config_path.exists():
            raise FileNotFoundError(f"Source config not found: {config_path}")
        self.config = CrawlConfig.from_yaml(str(config_path))
        self.fetcher = Fetcher(self.config)
        self.extractor = ContentExtractor()
        self.scheduler = URLScheduler(self.config)
        self.storage = RawStorage(self.config)
        self.stats = {"fetched": 0, "failed": 0, "skipped": 0, "saved": 0}

    def run(self) -> dict:
        """Main crawl loop. Returns stats dict."""
        logger.info(f"Starting crawl: {self.config.name}")
        logger.info(f"  Seeds: {len(self.config.seed_urls)}")
        logger.info(f"  Max pages: {self.config.max_pages}")
        logger.info(f"  Max depth: {self.config.max_depth}")
        logger.info(f"  Output: {self.config.output_path()}")
        logger.info(f"  Queue size: {self.scheduler.size()}")

        start_time = time.monotonic()

        try:
            while self.scheduler.has_next() and self.stats["fetched"] < self.config.max_pages:
                url_info = self.scheduler.next()
                if url_info is None:
                    break
                url, depth = url_info

                if depth > self.config.max_depth:
                    self.stats["skipped"] += 1
                    continue

                # Fetch
                fetch_result = self.fetcher.fetch(url)
                if fetch_result is None:
                    self.stats["failed"] += 1
                    continue
                self.stats["fetched"] += 1

                # Extract
                extracted = self.extractor.extract(fetch_result["html"], url)

                # Store
                self.storage.save(fetch_result, extracted)
                self.stats["saved"] += 1

                # Enqueue newly discovered links
                if depth < self.config.max_depth:
                    for link in extracted.get("links", []):
                        self.scheduler.add(link, depth + 1)

                # Progress indicator
                if self.stats["fetched"] % 10 == 0:
                    elapsed = time.monotonic() - start_time
                    rate = self.stats["fetched"] / elapsed if elapsed > 0 else 0
                    logger.info(
                        f"Progress: {self.stats['fetched']}/{self.config.max_pages} pages "
                        f"({rate:.1f} pages/min), queue: {self.scheduler.size()}"
                    )

        except KeyboardInterrupt:
            logger.info("Crawl interrupted by user.")

        elapsed = time.monotonic() - start_time
        self.storage.save_index()

        logger.info(f"Crawl finished in {elapsed:.0f}s")
        logger.info(
            f"  Fetched: {self.stats['fetched']}  "
            f"Failed: {self.stats['failed']}  "
            f"Skipped: {self.stats['skipped']}  "
            f"Saved: {self.stats['saved']}"
        )
        return self.stats
