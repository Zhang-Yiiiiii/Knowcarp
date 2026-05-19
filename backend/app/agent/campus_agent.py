"""Application-level agent that orchestrates QA requests."""

from app.models.schemas import HotQuestionResponse, QuestionRequest, QuestionResponse
from app.rag.answering import answer_question
from app.services.query_log import query_log_service


class CampusAgent:
    """Coordinate answering requests and query log persistence."""

    def answer(self, request: QuestionRequest) -> QuestionResponse:
        """Answer a user question and persist the query metadata.

        Args:
            request: User question payload from the CLI or HTTP layer.

        Returns:
            The final question response assembled by the RAG layer.
        """

        response = answer_question(request.question)
        query_log_service.record_question(
            question=request.question,
            user_id=request.user_id,
            mode=response.mode,
        )
        return response

    def hot_questions(self, limit: int = 10) -> HotQuestionResponse:
        """Return the most frequently asked questions from the query log.

        Args:
            limit: Maximum number of hot-question items to return.

        Returns:
            A response object containing the ranked hot questions.
        """

        return HotQuestionResponse(items=query_log_service.top_questions(limit=limit))


campus_agent = CampusAgent()
