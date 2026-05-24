"""Raw file loader strategy."""

from pathlib import Path

from llama_index.core import Document, SimpleDirectoryReader

from app.ingest.loader_strategy.base import DocumentLoaderStrategy
from app.ingest.loader_strategy.base import LoaderContext
from app.ingest.loader_strategy.helpers import EXCLUDED_EMBED_KEYS
from app.ingest.loader_strategy.helpers import EXCLUDED_LLM_KEYS
from app.ingest.loader_strategy.helpers import apply_document_options
from app.ingest.loader_strategy.helpers import build_file_metadata
from app.ingest.loader_strategy.helpers import load_metadata_options
from app.ingest.loader_strategy.helpers import metadata_sidecar_path

RAW_FILE_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}


class RawFileLoaderStrategy(DocumentLoaderStrategy):
    """Load campus raw files and merge optional metadata sidecars."""

    def matches(self, context: LoaderContext) -> bool:
        return context.suffix in RAW_FILE_EXTENSIONS

    def load_documents(self, context: LoaderContext) -> list[Document]:
        options = load_metadata_options(metadata_sidecar_path(context.path))
        reader = SimpleDirectoryReader(
            input_files=[str(context.path)],
            filename_as_id=True,
            file_metadata=lambda filename: build_file_metadata(
                Path(filename),
                options,
            ),
        )

        documents = reader.load_data()
        for document in documents:
            apply_document_options(
                document,
                excluded_embed_metadata_keys=options[EXCLUDED_EMBED_KEYS],
                excluded_llm_metadata_keys=options[EXCLUDED_LLM_KEYS],
            )

        return documents