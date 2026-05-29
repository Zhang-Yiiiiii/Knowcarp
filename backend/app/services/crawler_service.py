"""Crawler service: trigger / stop incremental crawls, track status, read manifests and logs."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parents[3]
KB_DIR = ROOT_DIR / "knowledgeBase"
LOGS_DIR = KB_DIR / "logs"
MANIFEST_PATH = KB_DIR / "crawl_manifest.json"
HISTORY_PATH = LOGS_DIR / "run_history.jsonl"
SCHEDULE_CONFIG_PATH = LOGS_DIR / "scheduler_config.json"

_SCHEDULE_DEFAULTS = {
    "enabled": False,
    "interval_hours": 6,
    "last_run": None,
    "next_run": None,
}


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


def read_log_bytes(filename: str) -> bytes:
    """Read the full log file as bytes (for download)."""
    safe = Path(filename).name
    log_path = LOGS_DIR / safe
    if not log_path.exists():
        raise FileNotFoundError(f"Log file not found: {safe}")
    return log_path.read_bytes()


def _append_history(result: str, duration_sec: float, error: str = "") -> None:
    """Append a run history record in JSONL format."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    total = 0
    sc = 0
    manifest = read_manifest()
    if manifest:
        sc = len(manifest.get("sources", {}))
        for s in manifest.get("sources", {}).values():
            total += s.get("articles_count", 0)
    record = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "result": result,
        "duration_sec": round(duration_sec, 1),
        "error": error,
        "total_articles": total,
        "sources_count": sc,
    }
    with open(HISTORY_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def list_history(limit: int = 20) -> list[dict]:
    """Return recent run history, newest first."""
    if not HISTORY_PATH.exists():
        return []
    records: list[dict] = []
    with open(HISTORY_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    records.reverse()
    return records[:limit]


# ---------------------------------------------------------------------------
# source registry — maps source name → crawler config
# ---------------------------------------------------------------------------

from crawler.sites.scut import SCUT_LIST_PAGES

_SOURCE_REGISTRY: dict[str, dict] = {}
for _name, _url in SCUT_LIST_PAGES.items():
    _SOURCE_REGISTRY[_name] = {"type": "scut", "list_url": _url}

for _tag, _tag_name in [("6", "教务处-通知公告"), ("5", "教务处-新闻动态")]:
    _SOURCE_REGISTRY[_tag_name] = {"type": "jiaowu", "tag": _tag}

_WECHAT_ACCOUNTS = [
    "华南理工大学", "今日华园", "鲤工包打听", "华工后勤",
    "华南理工大学图书馆", "华南理工大学研究生会", "华南理工大学学生会",
    "华工社联", "华南理工大学招生办", "华南理工大学就业指导中心",
]
for _acc in _WECHAT_ACCOUNTS:
    _SOURCE_REGISTRY[_acc] = {"type": "wechat", "account": _acc}


def reset_source_manifest(source_name: str) -> bool:
    """Clear a single source from the crawl manifest, allowing full re-crawl.

    Returns False if the source wasn't in the manifest.
    """
    if not MANIFEST_PATH.exists():
        return False
    try:
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        sources = data.get("sources", {})
        if source_name not in sources:
            return False
        del sources[source_name]
        data["updated_at"] = datetime.now(timezone.utc).isoformat()
        MANIFEST_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except (json.JSONDecodeError, OSError):
        return False


# ---------------------------------------------------------------------------
# background runner (all sources)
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

        # -- WeChat (Sogou may be intermittently blocked) --
        if not status.stop_requested:
            status.set_stage("微信公众号…")
            from crawler.sites.wechat import WechatCrawler
            for acc in _WECHAT_ACCOUNTS:
                if status.stop_event.is_set():
                    break
                try:
                    crawler = WechatCrawler(
                        output_dir="knowledgeBase/wechat", source_name=acc,
                        delay=6.0, manifest=manifest,
                        stop_event=status.stop_event,
                    )
                    crawler.run_by_account(acc, max_pages=3)
                except Exception:
                    logger.exception("WeChat crawl failed: %s", acc)
                time.sleep(2.0)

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
            _append_history("stopped", elapsed)
            status.finish_stopped(duration=elapsed)
            logger.info("Crawl stopped by user after %.1fs", elapsed)
        else:
            elapsed = time.perf_counter() - started_at
            _append_history("success", elapsed)
            status.finish(success=True, duration=elapsed)
            logger.info("Crawl finished in %.1fs", elapsed)

    except Exception as exc:
        elapsed = time.perf_counter() - started_at
        _append_history("failed", elapsed, error=str(exc))
        status.finish(success=False, error=str(exc), duration=elapsed)
        logger.exception("Crawl failed")

    finally:
        os.chdir(old_cwd)
        if status.is_running:
            _append_history("failed", 0, error="unexpected termination")
            status.finish(success=False, error="unexpected termination")


# ---------------------------------------------------------------------------
# single-source runner
# ---------------------------------------------------------------------------


def _run_single_source_worker(source_name: str, reset: bool = False) -> None:
    """Crawl a single source in a background thread."""
    from crawler.utils.logging import setup_logging
    from crawler.core.manifest import CrawlManifest
    from crawler.sites.scut import ScutCrawler
    from crawler.sites.jiaowu import JiaowuCrawler
    from crawler.sites.wechat import WechatCrawler

    status = _status
    started_at = time.perf_counter()

    old_cwd = os.getcwd()
    os.chdir(str(ROOT_DIR))

    try:
        setup_logging(force=True)

        if reset:
            reset_source_manifest(source_name)

        manifest = CrawlManifest()
        cfg = _SOURCE_REGISTRY.get(source_name)

        if cfg is None:
            status.finish(success=False, error=f"未知来源: {source_name}")
            return

        typ = cfg["type"]
        status.set_stage(f"{source_name}")

        if typ == "scut":
            crawler = ScutCrawler(
                output_dir=f"knowledgeBase/scut/{source_name}",
                list_url=cfg["list_url"], source_name=source_name,
                delay=2.0, manifest=manifest,
                stop_event=status.stop_event,
            )
            crawler.run(incremental=not reset)
        elif typ == "jiaowu":
            crawler = JiaowuCrawler(
                output_dir=f"knowledgeBase/scut/{source_name}",
                source_name=source_name, tag=cfg["tag"],
                delay=2.0, manifest=manifest,
                stop_event=status.stop_event,
            )
            crawler.run(incremental=not reset)
        elif typ == "wechat":
            crawler = WechatCrawler(
                output_dir="knowledgeBase/wechat", source_name=source_name,
                delay=6.0, manifest=manifest,
                stop_event=status.stop_event,
            )
            crawler.run_by_account(cfg["account"], max_pages=3)

        # Merge updated manifest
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
            _append_history("stopped", elapsed)
            status.finish_stopped(duration=elapsed)
        else:
            elapsed = time.perf_counter() - started_at
            _append_history("success", elapsed)
            status.finish(success=True, duration=elapsed)

    except Exception as exc:
        elapsed = time.perf_counter() - started_at
        _append_history("failed", elapsed, error=str(exc))
        status.finish(success=False, error=str(exc), duration=elapsed)
        logger.exception("Single-source crawl failed: %s", source_name)

    finally:
        os.chdir(old_cwd)
        if status.is_running:
            _append_history("failed", 0, error="unexpected termination")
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


def start_single_source(source_name: str, reset: bool = False) -> str:
    """Start a single-source crawl in a background thread.

    Returns "already_running" if a crawl is in progress, "unknown_source"
    if the source_name is not registered, otherwise "started".
    """
    status = _status
    if status.is_running:
        return "already_running"

    if source_name not in _SOURCE_REGISTRY:
        return "unknown_source"

    status.start()
    t = threading.Thread(
        target=_run_single_source_worker, args=(source_name, reset),
        daemon=True, name=f"crawler-{source_name}",
    )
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


# ---------------------------------------------------------------------------
# scheduler
# ---------------------------------------------------------------------------

_scheduler_thread: threading.Thread | None = None
_scheduler_stop = threading.Event()


def _load_schedule_config() -> dict:
    if not SCHEDULE_CONFIG_PATH.exists():
        return dict(_SCHEDULE_DEFAULTS)
    try:
        data = json.loads(SCHEDULE_CONFIG_PATH.read_text(encoding="utf-8"))
        merged = dict(_SCHEDULE_DEFAULTS)
        merged.update(data)
        return merged
    except (json.JSONDecodeError, OSError):
        return dict(_SCHEDULE_DEFAULTS)


def _save_schedule_config(config: dict) -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    SCHEDULE_CONFIG_PATH.write_text(
        json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8",
    )


def get_schedule() -> dict:
    """Return the current scheduler configuration."""
    config = _load_schedule_config()
    # Compute next_run if not set
    if config["enabled"] and config["next_run"] is None and config["last_run"] is not None:
        try:
            last = datetime.fromisoformat(config["last_run"])
            config["next_run"] = (last + timedelta(hours=config["interval_hours"])).isoformat()
        except (ValueError, TypeError):
            config["next_run"] = datetime.now(timezone.utc).isoformat()
    return config


def update_schedule(enabled: bool | None = None, interval_hours: int | None = None) -> dict:
    """Update scheduler config and return the new state."""
    config = _load_schedule_config()
    if enabled is not None:
        config["enabled"] = enabled
    if interval_hours is not None:
        if interval_hours < 1 or interval_hours > 168:  # 1h ~ 1 week
            raise ValueError("interval_hours must be between 1 and 168")
        config["interval_hours"] = interval_hours
    if config["enabled"] and config["next_run"] is None:
        config["next_run"] = datetime.now(timezone.utc).isoformat()
    _save_schedule_config(config)
    return config


def _scheduler_loop() -> None:
    """Background daemon: check every 60s whether it's time for a scheduled crawl."""
    logger.info("Scheduler thread started")
    while not _scheduler_stop.is_set():
        _scheduler_stop.wait(60)
        if _scheduler_stop.is_set():
            break
        try:
            config = _load_schedule_config()
            if not config.get("enabled"):
                continue
            if _status.is_running:
                continue

            now = datetime.now(timezone.utc)
            next_run_str = config.get("next_run")
            if next_run_str is None:
                continue

            try:
                next_run = datetime.fromisoformat(next_run_str)
            except (ValueError, TypeError):
                continue

            if now >= next_run:
                logger.info("Scheduler: triggering scheduled crawl")
                start_crawl_background()

                config["last_run"] = now.isoformat()
                config["next_run"] = (
                    now + timedelta(hours=config["interval_hours"])
                ).isoformat()
                _save_schedule_config(config)
        except Exception:
            logger.exception("Scheduler check failed")
    logger.info("Scheduler thread stopped")


def start_scheduler() -> None:
    """Start the scheduler background thread (idempotent)."""
    global _scheduler_thread
    if _scheduler_thread is not None and _scheduler_thread.is_alive():
        return
    _scheduler_stop.clear()
    _scheduler_thread = threading.Thread(
        target=_scheduler_loop, daemon=True, name="crawler-scheduler",
    )
    _scheduler_thread.start()


def stop_scheduler() -> None:
    """Signal the scheduler thread to stop."""
    _scheduler_stop.set()
