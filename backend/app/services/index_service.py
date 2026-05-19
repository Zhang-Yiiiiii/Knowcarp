"""Index build and load service for the campus knowledge base."""

from datetime import datetime
from pathlib import Path
import shutil

from llama_index.core import Settings as LlamaSettings
from llama_index.core import StorageContext, VectorStoreIndex, load_index_from_storage
from llama_index.core.node_parser import SentenceSplitter
from llama_index.embeddings.huggingface import HuggingFaceEmbedding

from app.config import settings
from app.ingest.loaders import load_documents
from app.llm_factory import build_openai_llm
from app.models.schemas import BuildIndexResponse


class IndexService:
    """Coordinate index configuration, build, and load operations."""

    def __init__(self) -> None:
        """Initialize one-time configuration state."""

        self._is_configured = False

    def configure(self) -> None:
        """Apply LlamaIndex global settings once per process."""

        if self._is_configured:
            return

        LlamaSettings.embed_model = HuggingFaceEmbedding(
            model_name=settings.embedding_model
        )
        LlamaSettings.node_parser = SentenceSplitter(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )

        if settings.openai_api_key:
            LlamaSettings.llm = build_openai_llm()

        self._is_configured = True

    def build_index_from_directory(
        self, data_dir: Path, reset_index: bool = True
    ) -> BuildIndexResponse:
        """Build a vector index from supported files under the given directory.

        Args:
            data_dir: Root directory that contains the source knowledge files.
            reset_index: Whether to delete the previous local index before rebuild.

        Returns:
            Metadata describing the completed index build.

        Raises:
            FileNotFoundError: Raised when the source directory does not exist.
            ValueError: Raised when the directory contains no supported files.
        """

        documents = load_documents(data_dir)
        if not documents:
            raise ValueError(f"目录中未找到可导入的支持文件：{data_dir}")

        self.configure()
        if reset_index and settings.index_dir.exists():
            shutil.rmtree(settings.index_dir)

        settings.index_dir.mkdir(parents=True, exist_ok=True)

        index = VectorStoreIndex.from_documents(
            documents=documents,
            show_progress=True,
        )
        index.storage_context.persist(persist_dir=str(settings.index_dir))

        return BuildIndexResponse(
            collection_name=settings.collection_name,
            source_dir=str(data_dir),
            document_count=len(documents),
            indexed_at=datetime.utcnow(),
        )

    def load_index(self) -> VectorStoreIndex:
        """Load the persisted vector index from local storage.

        Returns:
            The vector index restored from the local persistence directory.

        Raises:
            RuntimeError: Raised when the local index directory is empty.
        """

        self.configure()
        if not settings.index_dir.exists() or not any(settings.index_dir.iterdir()):
            raise RuntimeError("知识库索引为空，请先构建索引再进行提问。")

        storage_context = StorageContext.from_defaults(
            persist_dir=str(settings.index_dir)
        )
        return load_index_from_storage(storage_context)


index_service = IndexService()
