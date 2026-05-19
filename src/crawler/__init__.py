from src.crawler.engine import CrawlerEngine

def run_crawl(source_name: str):
    """Convenience entry: crawl a named source (e.g. 'scut')."""
    engine = CrawlerEngine(source_name)
    engine.run()
