"""Query log persistence and hot-question aggregation helpers."""

import json
from collections import Counter

from app.config import settings
from app.models.schemas import HotQuestionItem
from app.utils.time_utils import utc_now


class QueryLogService:
    """Persist user questions and compute hot-question statistics."""

    def __init__(self) -> None:
        """Initialize the query log storage path."""

        self.log_path = settings.logs_dir / "query_log.jsonl"

    def record_question(self, question: str, user_id: str | None, mode: str) -> None:
        """Append one question record to the JSONL query log.

        Args:
            question: Raw question text from the user.
            user_id: Optional user identifier for later analysis.
            mode: Answer mode used for this query, such as retrieval-only.
        """

        settings.logs_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "question": question.strip(),
            "user_id": user_id,
            "mode": mode,
            "timestamp": utc_now().isoformat(),
        }
        with self.log_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")

    def top_questions(self, limit: int = 10) -> list[HotQuestionItem]:
        """Return the most common questions from the query log.

        Args:
            limit: Maximum number of ranked items to return.

        Returns:
            Ranked hot-question items aggregated from the JSONL log.
        """

        if not self.log_path.exists():
            return []

        counts: Counter[str] = Counter()
        with self.log_path.open("r", encoding="utf-8") as file:
            for line in file:
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    # Ignore malformed legacy lines so one bad record does not
                    # block hot-question aggregation for the whole log.
                    continue
                question = str(record.get("question", "")).strip()
                if question:
                    counts[question] += 1

        return [
            HotQuestionItem(question=question, count=count)
            for question, count in counts.most_common(limit)
        ]


query_log_service = QueryLogService()
