"""CLI entry point for asking one question against the knowledge base."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    # Scripts run from the repository root, so backend/ must be added for
    # absolute imports under app.* to resolve consistently.
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent.campus_agent import campus_agent
from app.models.schemas import QuestionRequest


def main() -> None:
    """Parse CLI input, execute one question, and print JSON output.

    Raises:
        SystemExit: Raised when the CLI question argument is missing.
    """

    if len(sys.argv) < 2:
        raise SystemExit('Usage: python scripts/ask.py "食堂几点关门？"')

    request = QuestionRequest(question=sys.argv[1])
    response = campus_agent.answer(request)
    print(response.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
