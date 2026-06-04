"""Unified logging setup for all crawlers."""
import logging
import sys
from pathlib import Path
from datetime import datetime


def setup_logging(level: int = logging.INFO, log_dir: str = "knowledgeBase/logs",
                  force: bool = False):
    """Configure root logger with console + file output.

    When *force* is True, clears all existing handlers first (used by the
    backend crawler service).  Otherwise appends handlers only if the root
    logger has none yet, avoiding duplicate log lines on repeated calls.
    """
    root = logging.getLogger()
    if not force and root.handlers:
        return None  # already configured, skip

    Path(log_dir).mkdir(parents=True, exist_ok=True)

    log_file = Path(log_dir) / f"crawl_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)-5s] %(name)s: %(message)s",
        datefmt="%m-%d %H:%M:%S",
    )

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(fmt)

    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)

    if force:
        root.handlers.clear()
    root.setLevel(logging.DEBUG)
    root.addHandler(console)
    root.addHandler(fh)

    return log_file
