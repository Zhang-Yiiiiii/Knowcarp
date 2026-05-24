"""CLI entry point for syncing knowledgeBase into data/raw."""

from pathlib import Path
import json
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    # Scripts run from the repository root, so backend/ must be added for
    # absolute imports under app.* to resolve consistently.
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.ingest.knowledgebase_sync import sync_knowledgebase


def main() -> None:
    """Sync knowledgeBase crawler outputs into normalized raw artifacts."""

    result = sync_knowledgebase(
        settings.knowledgebase_dir,
        settings.knowledgebase_sync_dir,
        min_text_length=settings.knowledgebase_min_text_length,
        reset_output=True,
    )
    print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()