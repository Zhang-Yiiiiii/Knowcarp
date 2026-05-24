"""FAQ JSON loader strategy."""

from app.ingest.loader_strategy.base import JsonDocumentLoaderStrategy
from app.ingest.loader_strategy.base import LoaderContext
from app.ingest.loader_strategy.faq_support import faq_documents_from_payload
from app.ingest.loader_strategy.faq_support import is_faq_payload

FAQ_PATH_HINTS = {"faq", "faqs", "qa", "问答"}


class FaqJsonLoaderStrategy(JsonDocumentLoaderStrategy):
    """Load FAQ documents from FAQ-style JSON inputs."""

    def matches_json(self, context: LoaderContext, payload: object) -> bool:
        return context.has_path_hint(FAQ_PATH_HINTS) or is_faq_payload(payload)

    def load_from_payload(
        self, context: LoaderContext, payload: object
    ) -> list:
        return faq_documents_from_payload(context.path, payload)