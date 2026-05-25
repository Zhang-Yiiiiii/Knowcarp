"""Index build and load service for the campus knowledge base."""

from pathlib import Path
import shutil

from llama_index.core import Settings as LlamaSettings
from llama_index.core import StorageContext, VectorStoreIndex, load_index_from_storage
from llama_index.core.node_parser import SentenceSplitter
from llama_index.embeddings.huggingface import HuggingFaceEmbedding

from app.config import settings
from app.ingest.loaders import load_documents
from app.models.schemas import BuildIndexResponse
from app.utils.time_utils import utc_now


class IndexService:
    """Coordinate index configuration, build, and load operations."""

    def __init__(self) -> None:
        """Initialize one-time configuration state."""

        self._is_configured = False
        self._cached_index: VectorStoreIndex | None = None

    def configure(self) -> None:
        """Apply LlamaIndex global settings once per process."""

        if self._is_configured:
            return

        embedding_source = settings.embedding_model_source
        if settings.embedding_model_path is not None:
            embedding_path = Path(embedding_source)
            if not embedding_path.exists():
                raise RuntimeError(
                    "EMBEDDING_MODEL_PATH 指向的本地 embedding 模型目录不存在："
                    f"{embedding_path}。请先下载 BAAI/bge-small-zh-v1.5 到本地，"
                    "或移除 EMBEDDING_MODEL_PATH 让程序按 EMBEDDING_MODEL 远程加载。"
                )

        try:
            LlamaSettings.embed_model = HuggingFaceEmbedding(
                model_name=embedding_source
            )
        except Exception as exc:
            raise RuntimeError(
                "加载 embedding 模型失败。当前模型来源为 "
                f"{embedding_source!r}。如果网络无法访问 Hugging Face，请先把 "
                "BAAI/bge-small-zh-v1.5 下载到本地，并在 .env 中设置 "
                "EMBEDDING_MODEL_PATH=/path/to/bge-small-zh-v1.5。"
            ) from exc
        LlamaSettings.node_parser = SentenceSplitter(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )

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
        self._cached_index = None
        if reset_index and settings.index_dir.exists():
            shutil.rmtree(settings.index_dir)

        settings.index_dir.mkdir(parents=True, exist_ok=True)

        index = VectorStoreIndex.from_documents(
            documents=documents,
            show_progress=True,
        )
        index.storage_context.persist(persist_dir=str(settings.index_dir))
        self._cached_index = index

        return BuildIndexResponse(
            collection_name=settings.collection_name,
            source_dir=str(data_dir),
            document_count=len(documents),
            indexed_at=utc_now(),
        )

    def load_index(self) -> VectorStoreIndex:
        """Load the persisted vector index from local storage.

        Returns:
            The vector index restored from the local persistence directory.

        Raises:
            RuntimeError: Raised when the local index directory is empty.
        """

        if self._cached_index is not None:
            return self._cached_index

        self.configure()
        if not settings.index_dir.exists() or not any(settings.index_dir.iterdir()):
            raise RuntimeError("知识库索引为空，请先构建索引再进行提问。")

        storage_context = StorageContext.from_defaults(
            persist_dir=str(settings.index_dir)
        )
        self._cached_index = load_index_from_storage(storage_context)
        return self._cached_index


index_service = IndexService()
