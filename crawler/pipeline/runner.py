"""Pipeline — validate → clean → relevancy → dedup → rebuild resource/ in-place.

Keeps resource/files/ intact (manual documents).
resource/scut/ and resource/wechat/ get rebuilt from clean data.
"""

from __future__ import annotations

import csv, logging, re, shutil
from collections import defaultdict
from pathlib import Path

from crawler.pipeline.validator import Validator
from crawler.pipeline.cleaner import Cleaner
from crawler.pipeline.relevancy import Relevancy
from crawler.pipeline.dedup import Deduplicator

logger = logging.getLogger(__name__)


class Pipeline:
    """Validate, clean, filter, deduplicate, and rewrite resource/ in-place."""

    def __init__(self, resource_dir: str = "knowledgeBase"):
        self.resource_dir = Path(resource_dir)

    def run(self):
        # Step 1: Validate
        logger.info("=" * 50)
        logger.info("Step 1/5: Validator")
        validator = Validator()
        items = validator.validate_all(str(self.resource_dir))
        logger.info("  Pass: %d  |  Reject: %d", len(items), len(validator.rejects))

        # Step 2: Clean
        logger.info("Step 2/5: Cleaner")
        items = Cleaner().clean(items)

        # Step 3: Relevancy
        logger.info("Step 3/5: Relevancy")
        items = Relevancy().filter(items)

        # Step 4: Dedup
        logger.info("Step 4/5: Deduplicator")
        items = Deduplicator().deduplicate(items)

        # Step 5: Rebuild resource/ in-place
        logger.info("Step 5/5: Rebuild → %s", self.resource_dir)
        self._rebuild(items)

        logger.info("Pipeline complete: %d articles", len(items))
        return len(items)

    def _rebuild(self, items):
        # Save resource/files/ temporarily (unique name to survive crashes)
        files_dir = self.resource_dir / "files"
        files_backup = None
        if files_dir.exists():
            import uuid
            files_backup = self.resource_dir.parent / f"_files_tmp_{uuid.uuid4().hex[:8]}"
            shutil.move(str(files_dir), str(files_backup))

        # Wipe and recreate resource/
        if self.resource_dir.exists():
            shutil.rmtree(str(self.resource_dir))
        self.resource_dir.mkdir(parents=True, exist_ok=True)

        # Restore files/
        if files_backup and files_backup.exists():
            shutil.move(str(files_backup), str(files_dir))

        # Split by type
        scut = [i for i in items if i.source_type == "official_website"]
        wechat = [i for i in items if i.source_type == "wechat"]

        self._write_group(self.resource_dir / "scut", scut)
        self._write_group(self.resource_dir / "wechat", wechat)

    def _write_group(self, root: Path, items):
        groups = defaultdict(list)
        for item in items:
            src = item.source or "未分类"
            groups[src].append(item)

        for source, src_items in sorted(groups.items()):
            safe = re.sub(r"[^\w一-鿿\-]", "_", source)[:50]
            folder = root / safe
            folder.mkdir(parents=True, exist_ok=True)

            rows, used = [], set()
            for item in src_items:
                safe_title = re.sub(r"[^\w一-鿿\-]", "_",
                                    item.title.strip())[:60].strip("_") or "untitled"
                date = item.publish_date or "nodate"
                base = f"{date}_{safe_title}"
                name, n = base, 1
                while name in used:
                    name = f"{base}_{n}"
                    n += 1
                used.add(name)

                fname = f"{name}.txt"
                (folder / fname).write_text(item.content, encoding="utf-8")
                rows.append([fname, item.title, getattr(item, "url", ""),
                             date, item.content_length])

            idx = folder / "index.csv"
            with open(idx, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(["filename", "title", "url", "date", "content_length"])
                w.writerows(rows)

            logger.info("  %s/%s: %d", root.name, source, len(src_items))
