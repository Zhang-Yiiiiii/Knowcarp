"""Crawler service: trigger incremental crawls, track status, read manifests and logs."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parents[3]
KB_DIR = ROOT_DIR / "knowledgeBase"
LOGS_DIR = KB_DIR / "logs"
MANIFEST_PATH = KB_DIR / "crawl_manifest.json"


class CrawlerStatus:
    """Thread-safe tracker for crawl run state."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.is_running = False
        self.last_run: str = ""
        self.last_result: str = ""  # "success" | "failed"
        self.last_error: str = ""
        self.last_duration_sec: float = 0
        self.current_stage: str = ""
        self.total_articles: int = 0

    def start(self) -> None:
        with self._lock:
            self.is_running = True
            self.last_error = ""
            self.last_result = ""
            self.current_stage = ""

    def finish(self, success: bool, error: str = "", duration: float = 0) -> None:
        with self._lock:
            self.is_running = False
            self.last_run = datetime.now(timezone.utc).isoformat()
            self.last_result = "success" if success else "failed"
            self.last_error = error
            self.last_duration_sec = duration
            self.current_stage = ""

    def set_stage(self, stage: str) -> None:
        with self._lock:
            self.current_stage = stage

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "is_running": self.is_running,
                "last_run": self.last_run,
                "last_result": self.last_result,
                "last_error": self.last_error,
                "last_duration_sec": self.last_duration_sec,
                "current_stage": self.current_stage,
            }


_status = CrawlerStatus()


def get_crawler_status() -> CrawlerStatus:
    return _status


def read_manifest() -> dict | None:
    """Return the crawl manifest as a dict, or None if not found."""
    if not MANIFEST_PATH.exists():
        return None
    try:
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def list_sources() -> list[dict]:
    """Return a flat list of source states from the manifest."""
    manifest = read_manifest()
    if manifest is None:
        return []
    return [
        {
            "name": s["name"],
            "last_crawl": s.get("last_crawl", ""),
            "articles_count": s.get("articles_count", 0),
            "last_article_date": s.get("last_article_date", ""),
            "newest_id_seen": s.get("newest_id_seen", ""),
        }
        for s in manifest.get("sources", {}).values()
    ]


def list_logs() -> list[dict]:
    """List available crawl log files, newest first."""
    if not LOGS_DIR.exists():
        return []
    entries = []
    for p in sorted(LOGS_DIR.glob("crawl_*.log"), reverse=True):
        stat = p.stat()
        entries.append({
            "filename": p.name,
            "size_bytes": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
        })
    return entries[:50]


def read_log(filename: str, tail_lines: int = 200) -> str:
    """Read a crawl log file. Only returns the last `tail_lines` lines."""
    safe = Path(filename).name  # prevent path traversal
    log_path = LOGS_DIR / safe
    if not log_path.exists():
        raise FileNotFoundError(f"Log file not found: {safe}")
    with open(log_path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    return "".join(lines[-tail_lines:])


# ---------------------------------------------------------------------------
# background runner
# ---------------------------------------------------------------------------


def _capture_log(log_file_path: Path, max_bytes: int = 128 * 1024) -> str:
    """Return the tail of the log file produced by this run."""
    try:
        content = log_file_path.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_bytes:
            content = content[-max_bytes:]
        return content
    except OSError:
        return ""


def _run_crawl_worker() -> None:
    """Run the full crawler pipeline in a background thread."""
    import sys

    from crawler.utils.logging import setup_logging

    status = _status
    started_at = time.perf_counter()

    # Ensure CWD is the project root so relative paths (knowledgeBase/) resolve
    old_cwd = os.getcwd()
    os.chdir(str(ROOT_DIR))

    try:
        # Configure fresh logging for this run
        log_file = setup_logging(force=True)

        status.set_stage("初始化完成，开始采集 SCUT 站点…")

        from crawler.core.manifest import CrawlManifest
        from crawler.sites.scut import ScutCrawler, SCUT_LIST_PAGES
        from crawler.sites.jiaowu import JiaowuCrawler

        manifest = CrawlManifest()

        # SCUT
        for name, list_url in SCUT_LIST_PAGES.items():
            if not status.is_running:
                break
            status.set_stage(f"SCUT — {name}")
            try:
                out_dir = f"knowledgeBase/scut/{name}"
                crawler = ScutCrawler(
                    output_dir=out_dir, list_url=list_url,
                    source_name=name, delay=2.0, manifest=manifest,
                )
                crawler.run(incremental=True)
            except Exception:
                logger.exception("SCUT crawl failed: %s", name)
            time.sleep(2.0)

        # 教务
        status.set_stage("教务通知公告…")
        for tag, tag_name in [("6", "教务处-通知公告"), ("5", "教务处-新闻动态")]:
            if not status.is_running:
                break
            status.set_stage(f"教务 — {tag_name}")
            try:
                crawler = JiaowuCrawler(
                    output_dir=f"knowledgeBase/scut/{tag_name}",
                    source_name=tag_name, tag=tag, delay=2.0,
                    manifest=manifest,
                )
                crawler.run(incremental=True)
            except Exception:
                logger.exception("Jiaowu crawl failed: %s", tag_name)
            time.sleep(2.0)

        # Merge
        status.set_stage("合并知识库…")
        try:
            from crawler.utils.launcher import merge_to_kb
            merge_to_kb()
        except Exception:
            logger.exception("KB merge failed")

        manifest.save()
        elapsed = time.perf_counter() - started_at
        status.finish(success=True, duration=elapsed)
        logger.info("Crawl finished in %.1fs", elapsed)

    except Exception as exc:
        elapsed = time.perf_counter() - started_at
        status.finish(success=False, error=str(exc), duration=elapsed)
        logger.exception("Crawl failed")

    finally:
        os.chdir(old_cwd)
        # Ensure is_running gets cleared even on catastrophic failure
        if status.is_running:
            status.finish(success=False, error="unexpected termination")


def start_crawl_background() -> str:
    """Start a crawl in a background thread.

    Returns:
        "already_running" if a crawl is in progress, otherwise "started".
    """
    status = _status
    if status.is_running:
        return "already_running"

    status.start()
    t = threading.Thread(target=_run_crawl_worker, daemon=True, name="crawler-worker")
    t.start()
    return "started"
