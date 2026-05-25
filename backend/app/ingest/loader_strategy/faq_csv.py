"""FAQ CSV loader strategy."""

import csv

from llama_index.core import Document

from app.ingest.loader_strategy.base import DocumentLoaderStrategy
from app.ingest.loader_strategy.base import LoaderContext
from app.ingest.loader_strategy.faq_support import faq_record_to_document


class CsvFaqLoaderStrategy(DocumentLoaderStrategy):
    """Load FAQ documents from CSV files."""

    def matches(self, context: LoaderContext) -> bool:
        return context.suffix == ".csv"

    def load_documents(self, context: LoaderContext) -> list[Document]:
        with context.path.open("r", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            return [
                faq_record_to_document(record, context.path, index)
                for index, record in enumerate(reader, start=1)
            ]
