"""approved 知识条目 → RAG 检索索引的入库协调层。

SQLite 里 ``status=approved`` 的条目是知识库的**真相源**，索引只是它的派生物：

- ``ingest_entry``：approve 或管理员新增 approved 条目时调——把这一条增量插入
  当前索引（索引未就绪则跳过，不报错）；若条目来自帖子审核，顺带标记对应帖子
  为已入库（终态，不再被重复审核）。
- ``approved_documents``：全量 rebuild 时调，返回所有 approved 条目的 Document，
  作为 ``extra_documents`` 合并进 build，保证 rebuild 不丢这些条目。
"""

from __future__ import annotations

from app.persistence.knowledge_store import KnowledgeEntry, KnowledgeEntryStore, knowledge_entry_store
from app.persistence.post_review_store import PostReviewStore, post_review_store
from app.services.index_service import IndexService, index_service
from app.services.post_review import POST_REVIEW_SOURCE

_PAGE_SIZE = 200


class KnowledgeIngestor:
    """Bridge approved knowledge entries into the retrieval index."""

    def __init__(
        self,
        *,
        index_service: IndexService = index_service,
        entry_store: KnowledgeEntryStore = knowledge_entry_store,
        review_store: PostReviewStore = post_review_store,
    ) -> None:
        self._index = index_service
        self._entries = entry_store
        self._reviews = review_store

    def ingest_entry(self, entry: KnowledgeEntry) -> bool:
        """把一条 approved 条目插入索引；帖子审核来源的顺带标记终态。

        Returns:
            是否即时插入成功。索引未就绪时为 ``False``——条目仍以 SQLite 的
            ``status=approved`` 为真相源，留待下次 rebuild 合并。
        """

        inserted = self._index.insert_knowledge_entry(
            entry_id=entry.id,
            question=entry.question,
            answer=entry.answer,
            keywords=entry.keywords,
            source=entry.source,
        )
        if entry.source == POST_REVIEW_SOURCE:
            # 管理员已通过 = 已纳入知识库真相源，帖子进终态（与即时插入是否成功无关）
            self._reviews.mark_ingested(entry.id)
        return inserted

    def approved_documents(self) -> list:
        """返回所有 approved 条目的 Document，供全量 build 合并。"""

        documents: list = []
        page = 1
        while True:
            result = self._entries.list(
                status="approved", page=page, page_size=_PAGE_SIZE
            )
            for entry in result.items:
                documents.append(
                    self._index.knowledge_entry_document(
                        entry_id=entry.id,
                        question=entry.question,
                        answer=entry.answer,
                        keywords=entry.keywords,
                        source=entry.source,
                    )
                )
            if not result.items or page * _PAGE_SIZE >= result.total:
                break
            page += 1
        return documents


knowledge_ingestor = KnowledgeIngestor()
