"""Index build and load service for the campus knowledge base."""

from pathlib import Path
import shutil

from llama_index.core import Document
from llama_index.core import Settings as LlamaSettings
from llama_index.core import StorageContext, VectorStoreIndex, load_index_from_storage
from llama_index.core.node_parser import SentenceSplitter
from llama_index.embeddings.huggingface import HuggingFaceEmbedding

from app.config import settings
from app.ingest.loaders import load_documents
from app.models.schemas import BuildIndexResponse
from app.utils.time_utils import utc_now


# 审核入库条目在 sources 面板里的出处标签——按 entry.source 区分来源类型
_ENTRY_FILE_NAME: dict[str, str] = {
    "admin": "管理员新增",
    "post_review": "帖子审核入库",
    "user_contribution": "用户贡献",
}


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
        self,
        data_dir: Path,
        reset_index: bool = True,
        extra_documents: list[Document] | None = None,
    ) -> BuildIndexResponse:
        """Build a vector index from supported files under the given directory.

        Args:
            data_dir: Root directory that contains the source knowledge files.
            reset_index: Whether to delete the previous local index before rebuild.
            extra_documents: Extra documents merged into the build, e.g. approved
                knowledge entries from SQLite — so a full rebuild does not drop
                admin/审核入库 的条目（SQLite 是 approved 条目的真相源）。

        Returns:
            Metadata describing the completed index build.

        Raises:
            FileNotFoundError: Raised when the source directory does not exist.
            ValueError: Raised when there is nothing to index at all.
        """

        documents = load_documents(data_dir)
        extra = list(extra_documents or [])
        if not documents and not extra:
            raise ValueError(f"目录中未找到可导入的支持文件：{data_dir}")
        all_documents = documents + extra

        self.configure()
        self._cached_index = None
        if reset_index and settings.index_dir.exists():
            shutil.rmtree(settings.index_dir)

        settings.index_dir.mkdir(parents=True, exist_ok=True)

        index = VectorStoreIndex.from_documents(
            documents=all_documents,
            show_progress=True,
        )
        index.storage_context.persist(persist_dir=str(settings.index_dir))
        self._cached_index = index

        return BuildIndexResponse(
            collection_name=settings.collection_name,
            source_dir=str(data_dir),
            document_count=len(all_documents),
            indexed_at=utc_now(),
        )

    @staticmethod
    def knowledge_entry_document(
        *,
        entry_id: str,
        question: str,
        answer: str,
        keywords: list[str] | None = None,
        source: str = "admin",
    ) -> Document:
        """把一条知识条目转成可索引的 Document（FAQ 风格文本 + 溯源 metadata）。

        `file_name` / `source_path` 必须填——前端 sources 面板按这两个字段显示出处，
        不填的话审核入库的条目在 sources 列表里会显示成一行没有标签的纯片段。
        """

        text = f"问题：{question}\n答案：{answer}"
        file_name = _ENTRY_FILE_NAME.get(source, _ENTRY_FILE_NAME["admin"])
        metadata: dict[str, str] = {
            "origin": "knowledge_entry",
            "entry_id": entry_id,
            "source": source,
            "file_name": file_name,
            "source_path": f"knowledge_entries/{entry_id}",
        }
        if keywords:
            metadata["keywords"] = ", ".join(keywords)
        return Document(text=text, metadata=metadata, doc_id=f"kb-entry-{entry_id}")

    def has_index(self) -> bool:
        """Whether a usable index exists (in memory or persisted on disk)."""

        if self._cached_index is not None:
            return True
        return settings.index_dir.exists() and any(settings.index_dir.iterdir())

    def insert_knowledge_entry(
        self,
        *,
        entry_id: str,
        question: str,
        answer: str,
        keywords: list[str] | None = None,
        source: str = "admin",
    ) -> bool:
        """把一条 approved 知识条目增量插入索引并持久化。

        索引尚未构建时返回 ``False``（不报错）——条目仍以 SQLite 里的
        ``status=approved`` 为真相源，留待下次全量 build 合并进来。

        Returns:
            是否成功即时插入到现有索引。
        """

        if not self.has_index():
            return False
        self.configure()
        index = self.load_index()
        # 先按稳定 ref_doc_id 删旧 nodes 再插——upsert 语义。llama-index 的
        # index.insert() 并不按 doc_id 去重：它把文档切成全新 node_id 的 nodes 追加，
        # 只更新 docstore 里的 document hash。若 PUT 改过 approved 条目后直接再 insert，
        # 旧内容的 nodes 会残留在向量库里继续被检索到（脏检索）。delete_ref_doc 对
        # 不存在的 ref_doc 是 no-op，所以首次插入同样安全、整体幂等。
        doc = self.knowledge_entry_document(
            entry_id=entry_id,
            question=question,
            answer=answer,
            keywords=keywords,
            source=source,
        )
        index.delete_ref_doc(doc.doc_id, delete_from_docstore=True)
        index.insert(doc)
        index.storage_context.persist(persist_dir=str(settings.index_dir))
        return True

    def delete_knowledge_entry(self, entry_id: str) -> bool:
        """从索引中删除指定 entry 的 Document 并持久化。

        用 ``knowledge_entry_document`` 里设置的稳定 ``doc_id=kb-entry-{entry_id}``
        定位，调 ``index.delete_ref_doc`` 把这一条相关的所有 nodes 也一并清掉。
        索引未就绪时返回 ``False``（不报错）——SQLite 已经把 entry 删了，下次
        rebuild 时 ``approved_documents`` 自然不会包含它。
        """

        if not self.has_index():
            return False
        self.configure()
        index = self.load_index()
        index.delete_ref_doc(f"kb-entry-{entry_id}", delete_from_docstore=True)
        index.storage_context.persist(persist_dir=str(settings.index_dir))
        return True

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
