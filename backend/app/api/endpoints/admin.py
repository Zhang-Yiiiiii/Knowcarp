"""Admin endpoints: knowledge entry CRUD + review queue + post-review pipeline.

Ref: fastapi/full-stack-fastapi-template — pagination as reusable dependency,
service-layer separation between endpoint and persistence.

approve / 新增 approved 条目时经 KnowledgeIngestor 真正写入 RAG 检索索引；
帖子 LLM 审核流水线把有价值的帖子问答喂进审核队列。
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import (
    PaginationParams,
    get_current_admin,
    get_knowledge_ingestor,
    get_knowledge_store,
    get_post_review_service,
    get_post_review_store,
    get_post_store,
)
from app.auth.admin import verify_admin
from app.auth.jwt import create_access_token
from app.auth.rate_limit import login_limiter
from app.persistence.user_store import UserRow
from app.models.schemas import (
    LoginRequest,
    LoginResponse,
    ApproveAction,
    KnowledgeEntryCreate,
    KnowledgeEntryItem,
    KnowledgeEntryListResponse,
    KnowledgeEntryUpdate,
    PostReviewLogItem,
    PostReviewLogListResponse,
    PostReviewRunResponse,
    ReviewAction,
)

router = APIRouter(prefix="/admin")


# ---- admin-only login (decoupled from user /auth/login) ----

@router.post("/login", response_model=LoginResponse)
def admin_login(request: LoginRequest) -> LoginResponse:
    """Dedicated admin login — only checks .env admin credentials.

    Completely decoupled from the users table and regular /auth/login.
    Issues a JWT linked to the real admin user record in the database.
    """
    if login_limiter.is_blocked(request.username):
        raise HTTPException(status_code=429, detail="登录尝试过于频繁，请 15 分钟后再试")

    if not verify_admin(request.username, request.password):
        login_limiter.record_failure(request.username)
        raise HTTPException(status_code=401, detail="管理员凭据错误")

    login_limiter.record_success(request.username)

    from app.persistence.user_store import user_store as us
    us.ensure_admin()
    admin = us.get_by_username(request.username)
    user_id = admin.id if admin else 0
    token = create_access_token(user_id=user_id, username=request.username, role="admin")
    return LoginResponse(access_token=token)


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


def _to_log_item(record, entry_status: str | None) -> PostReviewLogItem:
    return PostReviewLogItem(
        id=record.id,
        post_id=record.post_id,
        reviewed_at=record.reviewed_at,
        comment_count=record.comment_count,
        verdict=record.verdict,
        reason=record.reason,
        draft_title=record.draft_title,
        draft_content=record.draft_content,
        draft_board=record.draft_board,
        knowledge_entry_id=record.knowledge_entry_id,
        ingested=record.ingested,
        entry_status=entry_status,
        reviewed_comment_ids=record.reviewed_comment_ids,
        supporting_comment_ids=record.supporting_comment_ids,
        ignored_comment_ids=record.ignored_comment_ids,
    )


def _make_id() -> str:
    from uuid import uuid4

    return uuid4().hex[:12]


# ---- CRUD ----

@router.post("/entries", response_model=KnowledgeEntryItem)
def create_entry(
    body: KnowledgeEntryCreate,
    admin: UserRow = Depends(get_current_admin),
    store=Depends(get_knowledge_store),
    ingestor=Depends(get_knowledge_ingestor),
) -> KnowledgeEntryItem:
    entry = store.create(
        entry_id=_make_id(),
        question=body.question.strip(),
        answer=body.answer.strip(),
        keywords=body.keywords,
        source=body.source,
        status="approved" if body.source == "admin" else "pending",
        created_by=str(admin.id),
    )
    if entry.status == "approved":
        ingestor.ingest_entry(entry)  # 管理员直接新增的也立刻进检索
    return _to_item(entry)


@router.get("/entries", response_model=KnowledgeEntryListResponse)
def list_entries(
    pagination: PaginationParams = Depends(),
    status: str | None = None,
    source: str | None = None,
    admin: UserRow = Depends(get_current_admin),
    store=Depends(get_knowledge_store),
) -> KnowledgeEntryListResponse:
    result = store.list(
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
    store=Depends(get_knowledge_store),
) -> KnowledgeEntryItem:
    entry = store.get(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    return _to_item(entry)


@router.put("/entries/{entry_id}", response_model=KnowledgeEntryItem)
def update_entry(
    entry_id: str,
    body: KnowledgeEntryUpdate,
    admin: UserRow = Depends(get_current_admin),
    store=Depends(get_knowledge_store),
) -> KnowledgeEntryItem:
    fields: dict[str, object] = {}
    if body.question is not None:
        fields["question"] = body.question.strip()
    if body.answer is not None:
        fields["answer"] = body.answer.strip()
    if body.keywords is not None:
        fields["keywords"] = body.keywords
    updated = store.update(entry_id, **fields)
    if updated is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    return _to_item(updated)


@router.delete("/entries/{entry_id}")
def delete_entry(
    entry_id: str,
    admin: UserRow = Depends(get_current_admin),
    store=Depends(get_knowledge_store),
) -> dict:
    existed = store.delete(entry_id)
    if not existed:
        raise HTTPException(status_code=404, detail="条目不存在")
    return {"ok": True}


# ---- Review queue ----

@router.get("/review-queue", response_model=KnowledgeEntryListResponse)
def list_review_queue(
    pagination: PaginationParams = Depends(),
    admin: UserRow = Depends(get_current_admin),
    store=Depends(get_knowledge_store),
) -> KnowledgeEntryListResponse:
    result = store.list(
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
    body: ApproveAction = ApproveAction(),
    admin: UserRow = Depends(get_current_admin),
    store=Depends(get_knowledge_store),
    ingestor=Depends(get_knowledge_ingestor),
    post_store=Depends(get_post_store),
) -> KnowledgeEntryItem:
    entry = store.get(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    if entry.status != "pending":
        raise HTTPException(status_code=400, detail="只能审批待审核的条目")
    now = datetime.now(timezone.utc)
    updated = store.update(
        entry_id,
        status="approved",
        reviewed_by=str(admin.id),
        reviewed_at=now.isoformat(),
    )
    ingestor.ingest_entry(updated)  # 通过即入库：增量插入索引 + 帖子来源标记终态
    # 把 admin 勾选的评论标为精选（不存在的 id 自动忽略，无副作用）
    if body.featured_comment_ids:
        post_store.mark_comments_featured(body.featured_comment_ids, featured=True)
    return _to_item(updated)


@router.post("/entries/{entry_id}/reject", response_model=KnowledgeEntryItem)
def reject_entry(
    entry_id: str,
    body: ReviewAction,
    admin: UserRow = Depends(get_current_admin),
    store=Depends(get_knowledge_store),
) -> KnowledgeEntryItem:
    entry = store.get(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    if entry.status != "pending":
        raise HTTPException(status_code=400, detail="只能审批待审核的条目")
    now = datetime.now(timezone.utc)
    updated = store.update(
        entry_id,
        status="rejected",
        reviewed_by=str(admin.id),
        reviewed_at=now.isoformat(),
        reject_reason=body.reason,
    )
    return _to_item(updated)


# ---- Post review pipeline ----

@router.post("/post-review/run", response_model=PostReviewRunResponse)
def run_post_review(
    admin: UserRow = Depends(get_current_admin),
    service=Depends(get_post_review_service),
) -> PostReviewRunResponse:
    """手动触发一轮帖子 LLM 审核：扫描帖子→判定→把有价值的写入审核队列。"""

    summary = service.run()
    return PostReviewRunResponse(
        scanned=summary.scanned,
        reviewed=summary.reviewed,
        valuable=summary.valuable,
    )


@router.get("/post-review/logs", response_model=PostReviewLogListResponse)
def list_post_review_logs(
    pagination: PaginationParams = Depends(),
    admin: UserRow = Depends(get_current_admin),
    review_store=Depends(get_post_review_store),
    entry_store=Depends(get_knowledge_store),
) -> PostReviewLogListResponse:
    """查看 LLM 审核轨迹（含被判无价值的），供管理员了解审核依据。

    join knowledge_entries.status 把对应 entry 的真实状态带出来，让面板能正确显示
    「已驳回 / 已入库 / 待审批 / —」——避免 reject 后面板还停留在「待审批」。
    """

    result = review_store.list_logs(page=pagination.page, page_size=pagination.page_size)
    items: list[PostReviewLogItem] = []
    for record in result.items:
        entry_status: str | None = None
        if record.knowledge_entry_id:
            entry = entry_store.get(record.knowledge_entry_id)
            entry_status = entry.status if entry is not None else None
        items.append(_to_log_item(record, entry_status))
    return PostReviewLogListResponse(
        items=items,
        total=result.total,
        page=pagination.page,
        page_size=pagination.page_size,
    )
