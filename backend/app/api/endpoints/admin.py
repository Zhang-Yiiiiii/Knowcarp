"""Admin endpoints: knowledge entry CRUD + review queue.

Ref: fastapi/full-stack-fastapi-template — pagination as reusable dependency,
service-layer separation between endpoint and persistence.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import PaginationParams, get_current_admin
from app.persistence.user_store import UserRow
from app.models.schemas import (
    KnowledgeEntryCreate,
    KnowledgeEntryItem,
    KnowledgeEntryListResponse,
    KnowledgeEntryUpdate,
    ReviewAction,
)
from app.persistence.knowledge_store import knowledge_entry_store

router = APIRouter(prefix="/admin")


def _to_item(entry) -> KnowledgeEntryItem:
    return KnowledgeEntryItem(
        id=entry.id,
        question=entry.question,
        answer=entry.answer,
        keywords=entry.keywords,
        source=entry.source,
        status=entry.status,
        reviewed_by=entry.reviewed_by,
        reviewed_at=entry.reviewed_at,
        reject_reason=entry.reject_reason,
        created_by=entry.created_by,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


def _make_id() -> str:
    from uuid import uuid4

    return uuid4().hex[:12]


# ---- CRUD ----

@router.post("/entries", response_model=KnowledgeEntryItem)
def create_entry(
    body: KnowledgeEntryCreate,
    admin: UserRow = Depends(get_current_admin),
) -> KnowledgeEntryItem:
    entry = knowledge_entry_store.create(
        entry_id=_make_id(),
        question=body.question.strip(),
        answer=body.answer.strip(),
        keywords=body.keywords,
        source=body.source,
        status="approved" if body.source == "admin" else "pending",
        created_by=admin.username,
    )
    return _to_item(entry)


@router.get("/entries", response_model=KnowledgeEntryListResponse)
def list_entries(
    pagination: PaginationParams = Depends(),
    status: str | None = None,
    source: str | None = None,
    admin: UserRow = Depends(get_current_admin),
) -> KnowledgeEntryListResponse:
    result = knowledge_entry_store.list(
        status=status,
        source=source,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return KnowledgeEntryListResponse(
        items=[_to_item(e) for e in result.items],
        total=result.total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/entries/{entry_id}", response_model=KnowledgeEntryItem)
def get_entry(
    entry_id: str,
    admin: UserRow = Depends(get_current_admin),
) -> KnowledgeEntryItem:
    entry = knowledge_entry_store.get(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    return _to_item(entry)


@router.put("/entries/{entry_id}", response_model=KnowledgeEntryItem)
def update_entry(
    entry_id: str,
    body: KnowledgeEntryUpdate,
    admin: UserRow = Depends(get_current_admin),
) -> KnowledgeEntryItem:
    fields: dict[str, object] = {}
    if body.question is not None:
        fields["question"] = body.question.strip()
    if body.answer is not None:
        fields["answer"] = body.answer.strip()
    if body.keywords is not None:
        fields["keywords"] = body.keywords
    updated = knowledge_entry_store.update(entry_id, **fields)
    if updated is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    return _to_item(updated)


@router.delete("/entries/{entry_id}")
def delete_entry(
    entry_id: str,
    admin: UserRow = Depends(get_current_admin),
) -> dict:
    existed = knowledge_entry_store.delete(entry_id)
    if not existed:
        raise HTTPException(status_code=404, detail="条目不存在")
    return {"ok": True}


# ---- Review queue ----

@router.get("/review-queue", response_model=KnowledgeEntryListResponse)
def list_review_queue(
    pagination: PaginationParams = Depends(),
    admin: UserRow = Depends(get_current_admin),
) -> KnowledgeEntryListResponse:
    result = knowledge_entry_store.list(
        status="pending",
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return KnowledgeEntryListResponse(
        items=[_to_item(e) for e in result.items],
        total=result.total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.post("/entries/{entry_id}/approve", response_model=KnowledgeEntryItem)
def approve_entry(
    entry_id: str,
    admin: UserRow = Depends(get_current_admin),
) -> KnowledgeEntryItem:
    entry = knowledge_entry_store.get(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    if entry.status != "pending":
        raise HTTPException(status_code=400, detail="只能审批待审核的条目")
    now = datetime.now(timezone.utc)
    updated = knowledge_entry_store.update(
        entry_id,
        status="approved",
        reviewed_by=admin.username,
        reviewed_at=now.isoformat(),
    )
    return _to_item(updated)


@router.post("/entries/{entry_id}/reject", response_model=KnowledgeEntryItem)
def reject_entry(
    entry_id: str,
    body: ReviewAction,
    admin: UserRow = Depends(get_current_admin),
) -> KnowledgeEntryItem:
    entry = knowledge_entry_store.get(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    if entry.status != "pending":
        raise HTTPException(status_code=400, detail="只能审批待审核的条目")
    now = datetime.now(timezone.utc)
    updated = knowledge_entry_store.update(
        entry_id,
        status="rejected",
        reviewed_by=admin.username,
        reviewed_at=now.isoformat(),
        reject_reason=body.reason,
    )
    return _to_item(updated)
