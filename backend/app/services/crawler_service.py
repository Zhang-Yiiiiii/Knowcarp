"""Crawler service: trigger / stop incremental crawls, track status, read manifests and logs."""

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
        self.stop_event = threading.Event()
        self.last_run: str = ""
        self.last_result: str = ""   # "success" | "stopped" | "failed"
        self.last_error: str = ""
        self.last_duration_sec: float = 0
        self.current_stage: str = ""

    # -- lifecycle -------------------------------------------------------

    def start(self) -> None:
        with self._lock:
            self.is_running = True
            self.stop_event.clear()
            self.last_error = ""
            self.last_result = ""
            self.current_stage = ""

    def finish(self, success: bool, error: str = "", duration: float = 0) -> None:
        with self._lock:
            self.is_running = False
            self.stop_event.clear()
            self.last_run = datetime.now(timezone.utc).isoformat()
            if self.last_result == "stopped":
                pass  # keep the stop label
            else:
                self.last_result = "success" if success else "failed"
            self.last_error = error
            self.last_duration_sec = duration
            self.current_stage = ""

    def request_stop(self) -> None:
        """Signal the worker to stop — sets threading.Event checked per article."""
        with self._lock:
            self.stop_event.set()
            self.current_stage = "正在停止…"

    def finish_stopped(self, duration: float = 0) -> None:
        """Mark the run as stopped by user."""
        with self._lock:
            self.is_running = False
            self.stop_event.clear()
            self.last_run = datetime.now(timezone.utc).isoformat()
            self.last_result = "stopped"
            self.last_duration_sec = duration
            self.current_stage = ""

    def set_stage(self, stage: str) -> None:
        with self._lock:
            self.current_stage = stage

    @property
    def stop_requested(self) -> bool:
        return self.stop_event.is_set()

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


# ---------------------------------------------------------------------------
# manifest / sources / logs
# ---------------------------------------------------------------------------


def read_manifest() -> dict | None:
    if not MANIFEST_PATH.exists():
        return None
    try:
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def list_sources() -> list[dict]:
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


def clear_logs() -> int:
    """Delete all crawl log files. Returns count of deleted files."""
    if not LOGS_DIR.exists():
        return 0
    count = 0
    for p in LOGS_DIR.glob("crawl_*.log"):
        try:
            p.unlink()
            count += 1
        except OSError:
            pass
    return count


def read_log(filename: str, tail_lines: int = 200) -> str:
    safe = Path(filename).name
    log_path = LOGS_DIR / safe
    if not log_path.exists():
        raise FileNotFoundError(f"Log file not found: {safe}")
    with open(log_path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    return "".join(lines[-tail_lines:])


# ---------------------------------------------------------------------------
# background runner
# ---------------------------------------------------------------------------


def _run_crawl_worker() -> None:
    """Run the full crawler pipeline in a background thread."""
    from crawler.utils.logging import setup_logging

    status = _status
    started_at = time.perf_counter()

    old_cwd = os.getcwd()
    os.chdir(str(ROOT_DIR))

    try:
        setup_logging(force=True)

        from crawler.core.manifest import CrawlManifest
        from crawler.sites.scut import ScutCrawler, SCUT_LIST_PAGES
        from crawler.sites.jiaowu import JiaowuCrawler

        manifest = CrawlManifest()

        # -- SCUT --
        for name, list_url in SCUT_LIST_PAGES.items():
            if status.stop_event.is_set():
                break
            status.set_stage(f"SCUT — {name}")
            try:
                out_dir = f"knowledgeBase/scut/{name}"
                crawler = ScutCrawler(
                    output_dir=out_dir, list_url=list_url,
                    source_name=name, delay=2.0, manifest=manifest,
                    stop_event=status.stop_event,
                )
                crawler.run(incremental=True)
            except Exception:
                logger.exception("SCUT crawl failed: %s", name)
            time.sleep(1.5)

        # -- 教务 --
        for tag, tag_name in [("6", "教务处-通知公告"), ("5", "教务处-新闻动态")]:
            if status.stop_event.is_set():
                break
            status.set_stage(f"教务 — {tag_name}")
            try:
                crawler = JiaowuCrawler(
                    output_dir=f"knowledgeBase/scut/{tag_name}",
                    source_name=tag_name, tag=tag, delay=2.0,
                    manifest=manifest,
                    stop_event=status.stop_event,
                )
                crawler.run(incremental=True)
            except Exception:
                logger.exception("Jiaowu crawl failed: %s", tag_name)
            time.sleep(1.5)

        # -- Merge --
        if not status.stop_requested:
            status.set_stage("合并知识库…")
            try:
                from crawler.utils.launcher import merge_to_kb
                merge_to_kb()
            except Exception:
                logger.exception("KB merge failed")

        manifest.save()

        if status.stop_requested:
            elapsed = time.perf_counter() - started_at
            status.finish_stopped(duration=elapsed)
            logger.info("Crawl stopped by user after %.1fs", elapsed)
        else:
            elapsed = time.perf_counter() - started_at
            status.finish(success=True, duration=elapsed)
            logger.info("Crawl finished in %.1fs", elapsed)

    except Exception as exc:
        elapsed = time.perf_counter() - started_at
        status.finish(success=False, error=str(exc), duration=elapsed)
        logger.exception("Crawl failed")

    finally:
        os.chdir(old_cwd)
        if status.is_running:
            status.finish(success=False, error="unexpected termination")


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------


def start_crawl_background() -> str:
    """Start a crawl in a background thread.

    Returns "already_running" if a crawl is in progress, otherwise "started".
    """
    status = _status
    if status.is_running:
        return "already_running"

    status.start()
    t = threading.Thread(target=_run_crawl_worker, daemon=True, name="crawler-worker")
    t.start()
    return "started"


def stop_crawl() -> str:
    """Request the running crawl to stop.

    Returns "not_running" if nothing is running, otherwise "stopping".
    """
    status = _status
    if not status.is_running:
        return "not_running"
    status.request_stop()
    return "stopping"
