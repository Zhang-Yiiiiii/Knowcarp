"""CLI entry point for rebuilding the local vector index."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    # Scripts run from the repository root, so backend/ must be added for
    # absolute imports under app.* to resolve consistently.
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.services.index_service import index_service


def main() -> None:
    """Rebuild the vector index from the configured raw data directory.

    Raises:
        FileNotFoundError: Raised when the configured raw directory is missing.
        ValueError: Raised when no supported source files are available.
    """

    result = index_service.build_index_from_directory(
        settings.raw_data_dir,
        reset_index=True,
    )
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
