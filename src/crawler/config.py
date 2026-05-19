from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class CrawlConfig:
    """Per-source crawl configuration."""
    name: str                          # e.g. "scut"
    seed_urls: list[str]               # Starting URLs
    allowed_domains: list[str]         # Only follow links within these domains
    max_depth: int = 3                 # Max link depth from seed
    max_pages: int = 200               # Max pages per crawl session
    delay_seconds: float = 2.0         # Base delay between requests
    delay_jitter: float = 1.0          # Random jitter added to delay
    request_timeout: int = 30          # HTTP timeout in seconds
    max_retries: int = 3               # Retry count on failure
    user_agent: str = (
        "KnowCarp/1.0 (CampusKnowledgeBot; research project)"
    )
    output_dir: str = "data/raw/crawled"  # Where to store scraped data
    respect_robots_txt: bool = True
    url_include_patterns: list[str] = field(default_factory=list)   # Regex patterns URLs must match
    url_exclude_patterns: list[str] = field(default_factory=list)   # Regex patterns to skip
    custom_headers: dict = field(default_factory=dict)

    @classmethod
    def from_yaml(cls, path: str) -> "CrawlConfig":
        import yaml
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return cls(**data)

    def output_path(self) -> Path:
        p = Path(self.output_dir) / self.name
        p.mkdir(parents=True, exist_ok=True)
        return p
