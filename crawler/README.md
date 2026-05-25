# KnowCarp Crawler

Campus data collection framework — SCUT official sites, WeChat public accounts, Baidu Tieba.

## Quick Start

```bash
# Install dependencies
pip install requests beautifulsoup4 lxml pyyaml playwright playwright-stealth python-docx

# Crawl all sources incrementally
python -m crawler.launcher
```

## Architecture

```
BaseCrawler                    # HTTP session, rate-limit, save to disk
├── ScutCrawler                # list.htm → /YYYY/MMDD/article pattern
│   └── JiaowuCrawler          # AJAX .do API override
├── WechatCrawler              # Sogou search → mp.weixin.qq.com detail
├── TiebaCrawler               # Playwright desktop list → mobile detail
└── CrawlManifest              # Incremental state per source
```

## Per-source usage

```python
from crawler import ScutCrawler, JiaowuCrawler, WechatCrawler, CrawlManifest

m = CrawlManifest()

# SCUT official site (26 list pages pre-configured)
c = ScutCrawler(output_dir="knowledgeBase/scut/图书馆-本馆资讯",
                list_url="https://www.lib.scut.edu.cn/7441/list.htm",
                source_name="图书馆-本馆资讯", manifest=m)
c.run(incremental=True)

# 教务 (tag=6 notification, tag=5 news)
c = JiaowuCrawler(output_dir="knowledgeBase/scut/教务处-通知公告",
                  source_name="教务处-通知公告", tag="6", manifest=m)
c.run(incremental=True)

# WeChat (via Sogou)
c = WechatCrawler(output_dir="knowledgeBase/wechat", source_name="鲤工包打听")
c.run_by_account("鲤工包打听", max_pages=3)
```

## Output structure

```
knowledgeBase/
├── scut/<source>/<hash>/
│   ├── raw.html        # original HTML
│   ├── extracted.txt   # cleaned text
│   └── meta.json       # {title, url, source, publish_date, fetched_at, content, content_length}
├── wechat/<hash>/      # same structure
├── tieba/<tab>/<hash>/ # same structure
├── crawl_manifest.json # incremental crawl state
└── logs/               # crawl run logs
```

## Testing

```bash
pytest crawler/tests/ -v
```

## Adding a new source

1. Subclass `BaseCrawler`
2. Implement `discover()` → return list of `{"url": ..., "title": ..., "date": ...}`
3. Optionally override `_extract_title()` and `_extract_content()`
4. Call `crawler.run()` or use the template directly

## Dependencies

| Package | Purpose |
|---------|---------|
| requests, beautifulsoup4, lxml | HTTP + HTML parse |
| pyyaml | Source config files |
| playwright, playwright-stealth | Tieba JS-rendered pages |
| pytest | Testing |
