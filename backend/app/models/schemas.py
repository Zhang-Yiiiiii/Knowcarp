"""Pydantic request and response schemas for the HTTP API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class BuildIndexRequest(BaseModel):
    """Payload for building or rebuilding the knowledge index."""

    data_dir: str | None = Field(
        default=None, description="Directory containing raw campus documents"
    )
    reset_index: bool = Field(
        default=True,
        description="Whether to rebuild the vector collection from scratch",
    )


class BuildIndexResponse(BaseModel):
    """Result returned after the index build finishes."""

    collection_name: str
    source_dir: str
    document_count: int
    indexed_at: datetime


class SourceSnippet(BaseModel):
    """One retrieved source snippet returned to the client."""

    source_path: str = ""
    file_name: str = ""
    snippet: str
    score: float | None = None
    source_type: str = "knowledge_base"


class ContributionSuggestion(BaseModel):
    """A ready-to-publish post draft suggested when the answer is missing."""

    title: str = Field(min_length=1, max_length=40)
    content: str = Field(min_length=1, max_length=1500)
    board: str = Field(min_length=1, max_length=50)


class GroundingInfo(BaseModel):
    """Whether the assistant found grounded evidence for the user question.

    Drives the frontend "contribute this question to the post board" card:
    when ``answer_found`` is ``False`` the ``contribution_suggestion`` carries a
    pre-written post draft. Only emitted on the ``rag+llm`` path; the
    retrieval-only fallback leaves it ``None``.
    """

    answer_found: bool
    top_score: float | None = None
    contribution_suggestion: ContributionSuggestion | None = None


AttachmentKind = Literal["image", "pdf", "markdown", "text", "docx"]


class ChatAttachmentRef(BaseModel):
    """Reference to one uploaded attachment bound to a chat message."""

    attachment_id: str = Field(min_length=1, max_length=100)


class ChatAttachment(BaseModel):
    """Persisted attachment metadata exposed to the frontend."""

    attachment_id: str
    kind: AttachmentKind
    mime_type: str
    file_name: str
    file_size: int
    summary: str = ""
    extracted_text: str = ""
    created_at: datetime


class ChatRequestMessage(BaseModel):
    """One incoming user message within a conversation."""

    message_id: str | None = Field(default=None, max_length=100)
    role: Literal["user"] = "user"
    content: str = Field(default="", max_length=4000)
    attachments: list[ChatAttachmentRef] = Field(default_factory=list)

    @field_validator("content")
    @classmethod
    def normalize_content(cls, value: str) -> str:
        """Strip surrounding whitespace from chat message text."""

        return value.strip()

    @model_validator(mode="after")
    def validate_message_payload(self) -> "ChatRequestMessage":
        """Require either user text or at least one uploaded attachment."""

        if self.content:
            if len(self.content) < 2:
                raise ValueError("消息文本长度必须在 2 到 4000 字符之间。")
            return self

        if self.attachments:
            return self

        raise ValueError("消息文本和附件不能同时为空。")


class ChatRequest(BaseModel):
    """Payload for creating one assistant turn in a conversation."""

    conversation_id: str | None = Field(default=None, max_length=100)
    user_id: str | None = Field(default=None, max_length=100)
    message: ChatRequestMessage
    stream: bool = False
    knowledge_base_id: str | None = Field(default=None, max_length=100)


class ChatResponseMessage(BaseModel):
    """One assistant message returned to the client."""

    message_id: str
    role: Literal["assistant"] = "assistant"
    content: str
    created_at: datetime
    parent_message_id: str


class ChatResponse(BaseModel):
    """Assistant turn payload returned by the chat endpoint."""

    conversation_id: str
    message: ChatResponseMessage
    mode: str
    knowledge_base_id: str
    sources: list[SourceSnippet] = Field(default_factory=list)
    finish_reason: str = "stop"
    grounding: GroundingInfo | None = None


class ConversationSummary(BaseModel):
    """One persisted conversation summary returned to the client."""

    conversation_id: str
    user_id: str | None = None
    knowledge_base_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    last_message_at: datetime
    last_message_preview: str
    message_count: int


class ConversationListResponse(BaseModel):
    """Collection of persisted conversation summaries."""

    items: list[ConversationSummary] = Field(default_factory=list)


class ConversationMessage(BaseModel):
    """One persisted user or assistant message in a conversation."""

    message_id: str
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    parent_message_id: str | None = None
    mode: str | None = None
    sources: list[SourceSnippet] = Field(default_factory=list)
    attachments: list[ChatAttachment] = Field(default_factory=list)


class ConversationMessagesResponse(BaseModel):
    """Conversation metadata and full persisted message history."""

    conversation_id: str
    user_id: str | None = None
    knowledge_base_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[ConversationMessage] = Field(default_factory=list)


class ChatStreamEvent(BaseModel):
    """Structured event emitted by the streaming chat endpoint."""

    event: str
    data: dict[str, Any] = Field(default_factory=dict)


class AttachmentUploadItem(BaseModel):
    """One uploaded chat attachment returned by the upload endpoint."""

    attachment: ChatAttachment


class AttachmentUploadResponse(BaseModel):
    """Collection of uploaded attachments accepted by the backend."""

    items: list[AttachmentUploadItem] = Field(default_factory=list)


class RetrievedAnswer(BaseModel):
    """Internal answer payload used by retrieval and fallback paths."""

    answer: str
    mode: str
    sources: list[SourceSnippet] = Field(default_factory=list)


class HotQuestionItem(BaseModel):
    """One item in the hot-question ranking."""

    question: str
    count: int


class HotQuestionResponse(BaseModel):
    """Collection of hot-question ranking items."""

    items: list[HotQuestionItem] = Field(default_factory=list)


class RecoItemModel(BaseModel):
    """One recommendation item returned to the client."""

    post_id: str
    title: str
    board: str
    reco_score: float
    reason: str | None = None
    content: str | None = None
    author_name: str | None = None
    author_user_id: str | None = None
    like_count: int = 0
    comment_count: int = 0
    collect_count: int = 0
    liked_by_me: bool = False
    collected_by_me: bool = False
    created_at: str | None = None
    ingested: bool = False  # 该帖是否有审核入库的知识条目（前端给特殊样式）


class RecommendationResponse(BaseModel):
    """Collection of recommendation items."""

    items: list[RecoItemModel] = Field(default_factory=list)


class PostEventItem(BaseModel):
    """One frontend post behavior event used by recommendation."""

    post_id: str = Field(min_length=1, max_length=100)
    event_type: Literal["impression", "read", "comment_open", "like"]
    scene: str = Field(default="feed", min_length=1, max_length=50)
    dwell_ms: int | None = Field(default=None, ge=0)


class PostEventBatchRequest(BaseModel):
    """Batch payload for post behavior tracking."""

    events: list[PostEventItem] = Field(min_length=1, max_length=50)


class PostEventBatchResponse(BaseModel):
    """Accepted post behavior event count."""

    accepted_count: int


class PostDetailResponse(BaseModel):
    """Single post detail returned to the frontend placeholder page."""

    post_id: str
    title: str
    board: str
    content: str
    author_name: str
    author_user_id: str | None = None
    created_at: str
    like_count: int = 0
    comment_count: int = 0
    collect_count: int = 0
    liked_by_me: bool = False
    collected_by_me: bool = False
    ingested: bool = False  # 该帖是否有审核入库的知识条目（前端给特殊样式 + 文案）


class PostCreateRequest(BaseModel):
    """Payload for publishing a user-created post."""

    title: str = Field(min_length=1, max_length=40)
    content: str = Field(min_length=1, max_length=1500)
    board: str = Field(min_length=1, max_length=50)

    @field_validator("title", "content", "board")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        """发布字段按去除首尾空白后的内容做非空校验。"""

        stripped = value.strip()
        if not stripped:
            raise ValueError("字段不能为空。")
        return stripped


class PostInteractionResponse(BaseModel):
    """Latest interaction state after a post action."""

    post_id: str
    like_count: int
    comment_count: int
    collect_count: int
    liked_by_me: bool
    collected_by_me: bool


class PostCommentCreateRequest(BaseModel):
    """Payload for creating a top-level comment or one-level reply."""

    content: str = Field(min_length=1, max_length=1000)
    parent_comment_id: str | None = Field(default=None, max_length=100)


class PostCommentResponse(BaseModel):
    """One post comment, optionally containing one-level replies."""

    comment_id: str
    post_id: str
    parent_comment_id: str | None = None
    author_name: str
    content: str
    created_at: str
    like_count: int = 0
    liked_by_me: bool = False
    reply_count: int = 0
    replies: list["PostCommentResponse"] = Field(default_factory=list)
    post_comment_count: int | None = None
    featured: bool = False  # admin 在 approve 时勾选的精选评论，前端徽章 + 置顶


class PostCommentListResponse(BaseModel):
    """Collection of comments for one post."""

    post_id: str
    sort: Literal["default", "latest"]
    items: list[PostCommentResponse] = Field(default_factory=list)


class PostCommentInteractionResponse(BaseModel):
    """Latest interaction state after a comment action."""

    comment_id: str
    post_id: str
    like_count: int
    liked_by_me: bool


class LeaderboardItemModel(BaseModel):
    """聚类后的排行榜单条目（"问的最多"）。"""

    rank: int
    representative: str  # 簇代表：簇内频次最高的措辞
    count: int  # 簇内成员总频次
    sample_question: str  # 点击后填入聊天框的样例（MVP = representative）


class LeaderboardResponse(BaseModel):
    """排行榜响应：含时间窗、数据源、计算时间、条目列表。"""

    window: Literal["daily", "weekly", "monthly"]
    data_source: Literal["real", "synthetic"]
    computed_at: datetime | None = None  # 快照计算时间；无快照时为 None
    items: list[LeaderboardItemModel] = Field(default_factory=list)


# ---------- auth ----------


class LoginRequest(BaseModel):
    """Login payload — works for both regular users and admins."""

    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=100)


class RegisterRequest(BaseModel):
    """User registration payload."""

    username: str = Field(min_length=2, max_length=50)
    password: str = Field(min_length=6, max_length=100)
    display_name: str = Field(default="", max_length=50)


class UserPublic(BaseModel):
    """Public-facing user info (no sensitive fields)."""

    id: int
    username: str
    display_name: str
    avatar: str
    role: str
    created_at: str


class AuthResponse(BaseModel):
    """Returned on successful login or registration.

    Includes both access and refresh tokens so the client can rotate
    credentials without forcing a full re-login.
    """

    access_token: str
    token_type: str = "bearer"
    refresh_token: str
    user: UserPublic


class LoginResponse(BaseModel):
    """Token response used by /auth/refresh — includes refreshed access + refresh tokens."""

    access_token: str
    token_type: str = "bearer"
    refresh_token: str | None = None


class UserInfoResponse(BaseModel):
    """Current authenticated user info (extended)."""

    id: int
    username: str
    role: str
    display_name: str
    avatar: str


# ---------- user profile ----------


class UserUpdateRequest(BaseModel):
    """Update own profile — every field is optional."""

    display_name: str | None = Field(None, max_length=50)
    email: str | None = Field(None, max_length=200)
    avatar: str | None = Field(None, max_length=1000)
    bio: str | None = Field(None, max_length=500)


class PasswordChangeRequest(BaseModel):
    """Change password — requires the current password."""

    old_password: str
    new_password: str = Field(min_length=6, max_length=100)


# ---------- admin / user management ----------


class AdminUserUpdateRequest(BaseModel):
    """Admin edits for a user (role, status, display name)."""

    role: str | None = Field(None, pattern="^(user|admin)$")
    status: str | None = Field(None, pattern="^(active|disabled)$")
    display_name: str | None = Field(None, max_length=50)


class UserListResponse(BaseModel):
    """Paginated user list for admin panel."""

    items: list[UserPublic]
    total: int
    page: int
    page_size: int


# ---------- admin / knowledge entry ----------


class KnowledgeEntryCreate(BaseModel):
    """Payload for creating a knowledge entry (admin direct add)."""

    question: str = Field(min_length=1, max_length=2000)
    answer: str = Field(min_length=1, max_length=8000)
    keywords: list[str] = Field(default_factory=list)
    source: Literal["admin", "user_contribution"] = "admin"


class KnowledgeEntryUpdate(BaseModel):
    """Payload for updating an existing knowledge entry."""

    question: str | None = Field(default=None, min_length=1, max_length=2000)
    answer: str | None = Field(default=None, min_length=1, max_length=8000)
    keywords: list[str] | None = None


class KnowledgeEntryItem(BaseModel):
    """One knowledge entry returned to the client."""

    id: str
    question: str
    answer: str
    keywords: list[str]
    source: str
    status: str
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    reject_reason: str | None = None
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


class KnowledgeEntryListResponse(BaseModel):
    """Paginated list of knowledge entries."""

    items: list[KnowledgeEntryItem]
    total: int
    page: int
    page_size: int


class ReviewAction(BaseModel):
    """Payload for approve / reject actions."""

    reason: str | None = Field(default=None, max_length=500)


class ApproveAction(BaseModel):
    """Payload for approve action.

    `featured_comment_ids`：approve 时把这些评论标为精选 + 置顶。前端 approve 界面
    预勾 LLM supporting 候选，admin 可调；不传或空表示「不挑精选评论」。
    """

    featured_comment_ids: list[str] = Field(default_factory=list)


class CommentFeatureAction(BaseModel):
    """Payload for /admin/comments/feature：批量设置精选状态（标 / 取消标）。"""

    comment_ids: list[str] = Field(min_length=1)
    featured: bool


class PostReviewRunResponse(BaseModel):
    """一轮帖子 LLM 审核的统计结果。"""

    scanned: int
    reviewed: int
    valuable: int


class PostReviewLogItem(BaseModel):
    """一条帖子 LLM 审核记录（后台可见的审核轨迹）。

    `entry_status` 由 endpoint 端按 knowledge_entry_id join knowledge_entries.status
    带出，前端按它显示「待审批 / 已入库 / 已驳回 / —」的真实状态，
    避免 reject 后面板还停留在「待审批」。
    """

    id: str
    post_id: str
    reviewed_at: datetime
    comment_count: int
    verdict: str
    reason: str
    draft_title: str | None = None
    draft_content: str | None = None
    draft_board: str | None = None
    knowledge_entry_id: str | None = None
    ingested: bool
    entry_status: str | None = None
    reviewed_comment_ids: list[str] = Field(default_factory=list)
    supporting_comment_ids: list[str] = Field(default_factory=list)
    ignored_comment_ids: list[str] = Field(default_factory=list)


class PostReviewLogListResponse(BaseModel):
    """Paginated list of post LLM-review logs."""

    items: list[PostReviewLogItem]
    total: int
    page: int
    page_size: int


class PostReviewStatusResponse(BaseModel):
    """帖子 LLM 审核流水线的运行时状态，供 admin 后台展示。"""

    running: bool
    last_run_at: datetime | None = None
    last_summary: PostReviewRunResponse | None = None
    last_error: str | None = None
    interval_seconds: float
    llm_configured: bool


class CandidateComment(BaseModel):
    """审核工作区里展示的一条评论原文。"""

    comment_id: str
    author_name: str
    content: str
    like_count: int = 0
    featured: bool = False


class ReviewCandidate(BaseModel):
    """审核工作区的一条待审候选——做决策所需的完整上下文一次给全。

    管理员据此一屏决定要不要把这条 AI 从帖子里挖出来的问答放进知识库：
    原帖全文 + 评论原文（采纳/忽略分组）+ AI 整理的问答草稿 + AI 判定理由。
    """

    entry_id: str
    question: str
    answer: str
    reason: str
    reviewed_at: datetime
    post_id: str
    post_title: str | None = None
    post_content: str | None = None
    post_missing: bool = False  # 原帖已被删时为 True
    supporting_comments: list[CandidateComment] = Field(default_factory=list)
    ignored_comments: list[CandidateComment] = Field(default_factory=list)


class ReviewCandidateListResponse(BaseModel):
    """审核工作区的待审候选列表。"""

    items: list[ReviewCandidate] = Field(default_factory=list)
    total: int


# ---------- social / interaction ----------

class FollowStatusResponse(BaseModel):
    """关注状态检查响应。"""
    is_following: bool


class FollowItem(BaseModel):
    """关注/粉丝列表中的单个用户。"""
    user_id: int
    username: str
    nickname: str
    avatar: str
    created_at: str


class FollowListResponse(BaseModel):
    """关注/粉丝列表分页响应。"""
    items: list[FollowItem]
    page: int
    page_size: int


class CollectItem(BaseModel):
    """收藏列表中的单个帖子。"""
    post_id: str
    title: str
    board: str
    author_user_id: int
    collected_at: str


class CollectListResponse(BaseModel):
    """收藏列表分页响应。"""
    items: list[CollectItem]
    page: int
    page_size: int


class ViewItem(BaseModel):
    """浏览历史中的单个帖子。"""
    post_id: str
    title: str
    board: str
    viewed_at: str


class ViewHistoryResponse(BaseModel):
    """浏览历史响应。"""
    items: list[ViewItem]


class ShareItem(BaseModel):
    """转发列表中的单个帖子。"""
    post_id: str
    title: str
    board: str
    shared_at: str


class ShareListResponse(BaseModel):
    """转发列表分页响应。"""
    items: list[ShareItem]
    page: int
    page_size: int


# ---- 通知 ----

class NotificationItem(BaseModel):
    """单条通知的公开表示。"""
    id: int
    type: str  # 'like' | 'collect' | 'comment' | 'system'
    title: str
    content: str
    is_read: bool
    created_at: str
    post_id: str | None = None
    sender_user_id: int
    sender_name: str | None = None  # 触发用户昵称，端点层填充


class NotificationListResponse(BaseModel):
    """通知列表分页响应。"""
    items: list[NotificationItem]
    page: int
    page_size: int


class UnreadCountResponse(BaseModel):
    """未读通知数量响应。"""
    unread_count: int


class ReadStatusResponse(BaseModel):
    """标记已读操作响应。"""
    ok: bool
