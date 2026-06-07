"""Admin endpoints: knowledge entry CRUD + review queue + post-review pipeline.

Ref: fastapi/full-stack-fastapi-template — pagination as reusable dependency,
service-layer separation between endpoint and persistence.

approve / 新增 approved 条目时经 KnowledgeIngestor 真正写入 RAG 检索索引；
帖子 LLM 审核流水线把有价值的帖子问答喂进审核队列。
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.dependencies import (
    PaginationParams,
    get_current_admin,
    get_knowledge_ingestor,
    get_knowledge_store,
    get_post_review_service,
    get_post_review_store,
    get_post_store,
)
from app.auth.jwt import create_access_token, create_refresh_token
from app.auth.rate_limit import get_client_ip, login_limiter
from app.auth.password import fake_verify, verify_password
from app.config import settings
from app.persistence.user_store import UserRow, user_store
from app.models.schemas import (
    LoginRequest,
    UserPublic,
    AuthResponse,
    ApproveAction,
    CandidateComment,
    CommentFeatureAction,
    KnowledgeEntryCreate,
    KnowledgeEntryItem,
    KnowledgeEntryListResponse,
    KnowledgeEntryUpdate,
    PostReviewLogItem,
    PostReviewLogListResponse,
    PostReviewRunResponse,
    PostReviewStatusResponse,
    ReviewCandidate,
    ReviewCandidateListResponse,
    ReviewAction,
)

router = APIRouter(prefix="/admin")


# ---- admin-only login (decoupled from user /auth/login) ----

@router.post("/login", response_model=AuthResponse)
def admin_login(request: LoginRequest, http_request: Request):
    """Dedicated admin login — IP-rate-limited, DB + bcrypt, role-gated.

    Only users with role='admin' may pass. Credentials are verified
    against the users table — .env is only used at bootstrap time
    (ensure_admin).
    """
    client_ip = get_client_ip(http_request)

    if login_limiter.is_blocked(client_ip):
        raise HTTPException(status_code=429, detail="登录尝试过于频繁，请 15 分钟后再试")

    user = user_store.get_by_username(request.username)

    if user is None:
        fake_verify()
        fake_verify()  # second call to match timing of branches below (2 bcrypt)
        remaining = login_limiter.record_failure(client_ip)
        raise HTTPException(status_code=401, detail=f"管理员凭据错误（剩余尝试次数：{remaining}）")

    if not verify_password(request.password, user.password):
        fake_verify()  # compensate for verify_password's bcrypt — keeps timing uniform
        remaining = login_limiter.record_failure(client_ip)
        raise HTTPException(status_code=401, detail=f"管理员凭据错误（剩余尝试次数：{remaining}）")

    if user.role != "admin":
        fake_verify()  # verify_password already ran 1 bcrypt; fake_verify = 2 bcrypt total
        remaining = login_limiter.record_failure(client_ip)
        raise HTTPException(status_code=401, detail=f"管理员凭据错误（剩余尝试次数：{remaining}）")

    if user.status != "active":
        fake_verify()  # match timing: 2 bcrypt like other failure branches
        login_limiter.record_failure(client_ip)
        raise HTTPException(status_code=403, detail="账户已被禁用，请联系管理员")

    login_limiter.record_success(client_ip)
    user_store.record_login(user.id)
    access_token = create_access_token(user.id, user.username, user.role)
    refresh_token = create_refresh_token(user.id)

    user_public = UserPublic(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        avatar=user.avatar,
        role=user.role,
        created_at=user.created_at,
    )

    return AuthResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=user_public,
    )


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
    ingestor=Depends(get_knowledge_ingestor),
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
    # 改的是已 approved 条目 → 必须重新插入索引，否则 SQLite 改了但检索还是旧内容
    # （doc_id 稳定，llama-index 会覆盖旧 Document）
    if updated.status == "approved":
        ingestor.ingest_entry(updated)
    return _to_item(updated)


@router.delete("/entries/{entry_id}")
def delete_entry(
    entry_id: str,
    admin: UserRow = Depends(get_current_admin),
    store=Depends(get_knowledge_store),
    ingestor=Depends(get_knowledge_ingestor),
) -> dict:
    # 删之前先抓 entry，删之后顺便清索引 + 翻回 post_review 终态（避免「entry 删了
    # 但帖子永远不会被重新捞回审核」的数据不一致）
    existing = store.get(entry_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    store.delete(entry_id)
    ingestor.forget_entry(existing)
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

def _flatten_comments(comments) -> dict:
    """把 list_comments 的顶层+一层 reply 拍平成 comment_id → record 的字典。"""

    flat: dict = {}
    for comment in comments or []:
        flat[comment.comment_id] = comment
        for reply in getattr(comment, "replies", []) or []:
            flat[reply.comment_id] = reply
    return flat


def _to_candidate_comment(record) -> CandidateComment:
    return CandidateComment(
        comment_id=record.comment_id,
        author_name=record.author_name,
        content=record.content,
        like_count=record.like_count,
        featured=getattr(record, "featured", False),
    )


@router.get("/post-review/candidates", response_model=ReviewCandidateListResponse)
def list_review_candidates(
    admin: dict = Depends(get_current_admin),
    entry_store=Depends(get_knowledge_store),
    review_store=Depends(get_post_review_store),
    post_store=Depends(get_post_store),
) -> ReviewCandidateListResponse:
    """审核工作区数据源：所有待审（pending + source=post_review）候选的完整上下文。

    每条把做决策所需的一切一次给全——原帖标题/正文、采纳/忽略评论原文、
    AI 整理的问答草稿、AI 判定理由——前端逐条精审不必反复请求。
    """

    result = entry_store.list(status="pending", source="post_review", page=1, page_size=200)
    candidates: list[ReviewCandidate] = []
    for entry in result.items:
        review = review_store.latest_by_entry(entry.id)
        post = post_store.get_post(review.post_id) if review else None
        comment_map = _flatten_comments(
            post_store.list_comments(review.post_id) if review else None
        )
        supporting = (
            [_to_candidate_comment(comment_map[cid]) for cid in review.supporting_comment_ids if cid in comment_map]
            if review
            else []
        )
        ignored = (
            [_to_candidate_comment(comment_map[cid]) for cid in review.ignored_comment_ids if cid in comment_map]
            if review
            else []
        )
        candidates.append(
            ReviewCandidate(
                entry_id=entry.id,
                question=entry.question,
                answer=entry.answer,
                reason=review.reason if review else "",
                reviewed_at=review.reviewed_at if review else entry.created_at,
                post_id=review.post_id if review else "",
                post_title=post.title if post else None,
                post_content=post.content if post else None,
                post_missing=review is not None and post is None,
                supporting_comments=supporting,
                ignored_comments=ignored,
            )
        )
    return ReviewCandidateListResponse(items=candidates, total=len(candidates))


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


@router.post("/comments/feature")
def feature_comments(
    body: CommentFeatureAction,
    admin: dict = Depends(get_current_admin),
    post_store=Depends(get_post_store),
) -> dict:
    """批量设置评论的精选状态（标精选 / 取消精选）。

    用于：①approve 流程把 LLM supporting 评论标精选；②admin 后悔了去取消。
    不属于任何帖子的 comment_id 静默忽略（rowcount=0），不报错。
    """

    affected = post_store.mark_comments_featured(
        list(body.comment_ids), featured=body.featured
    )
    return {"affected": affected}


@router.get("/post-review/status", response_model=PostReviewStatusResponse)
def get_post_review_status(
    admin: dict = Depends(get_current_admin),
    service=Depends(get_post_review_service),
) -> PostReviewStatusResponse:
    """运行时状态：定时间隔、上次运行时间、上次统计、上次错误、LLM 是否配好。

    管理员后台据此知道「后台定时任务到底是不是活着」「上次什么时候跑过」，
    LLM key 未配时显式标出。
    """

    status = service.get_status()
    last_summary = (
        PostReviewRunResponse(
            scanned=status.last_summary.scanned,
            reviewed=status.last_summary.reviewed,
            valuable=status.last_summary.valuable,
        )
        if status.last_summary is not None
        else None
    )
    return PostReviewStatusResponse(
        running=status.running,
        last_run_at=status.last_run_at,
        last_summary=last_summary,
        last_error=status.last_error,
        interval_seconds=status.interval_seconds,
        llm_configured=bool(settings.llm_api_key),
    )


@router.get("/post-review/logs/by-entry/{entry_id}", response_model=PostReviewLogItem)
def get_post_review_log_by_entry(
    entry_id: str,
    admin: dict = Depends(get_current_admin),
    review_store=Depends(get_post_review_store),
    entry_store=Depends(get_knowledge_store),
) -> PostReviewLogItem:
    """按 entry_id 取最近一条审核记录，供 approve UI 单查（绕开 50 条池上限）。"""

    record = review_store.latest_by_entry(entry_id)
    if record is None:
        raise HTTPException(status_code=404, detail="该 entry 没有关联的审核记录")
    entry_status: str | None = None
    if record.knowledge_entry_id:
        entry = entry_store.get(record.knowledge_entry_id)
        entry_status = entry.status if entry is not None else None
    return _to_log_item(record, entry_status)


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
