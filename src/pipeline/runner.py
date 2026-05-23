"""Pipeline runner — orchestrates Validator → Cleaner → Dedup → Writer."""

from __future__ import annotations

import logging

from src.pipeline.validator import Validator
from src.pipeline.cleaner import Cleaner
from src.pipeline.dedup import Deduplicator
from src.pipeline.writer import Writer

logger = logging.getLogger(__name__)


class Pipeline:
    """One-shot: validate → clean → deduplicate → persist."""

    def __init__(self, resource_dir: str = "resource", db_path: str = "data/KnowCarp.db"):
        self.resource_dir = resource_dir
        self.db_path = db_path

    def run(self):
        # Step 1: Validate
        logger.info("=" * 50)
        logger.info("Step 1/4: Validator")
        validator = Validator()
        items = validator.validate_all(self.resource_dir)
        logger.info("  Pass: %d  |  Reject: %d", len(items), len(validator.rejects))

        # Step 2: Clean
        logger.info("=" * 50)
        logger.info("Step 2/4: Cleaner")
        cleaner = Cleaner()
        items = cleaner.clean(items)

        # Step 3: Deduplicate
        logger.info("=" * 50)
        logger.info("Step 3/4: Deduplicator")
        deduper = Deduplicator()
        items = deduper.deduplicate(items)

        # Step 4: Write
        logger.info("=" * 50)
        logger.info("Step 4/4: Writer")
        writer = Writer(self.db_path)
        written = writer.write(items)
        writer.close()

        logger.info("=" * 50)
        logger.info("Pipeline complete: %d documents in %s", written, self.db_path)
        return written
