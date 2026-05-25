"""Pydantic request and response schemas for the HTTP API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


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


class ChatRequestMessage(BaseModel):
    """One incoming user message within a conversation."""

    message_id: str | None = Field(default=None, max_length=100)
    role: Literal["user"] = "user"
    content: str = Field(min_length=2, max_length=4000)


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


class RecommendationResponse(BaseModel):
    """Collection of recommendation items."""

    items: list[RecoItemModel] = Field(default_factory=list)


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


class LoginRequest(BaseModel):
    """Admin login payload."""

    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=100)


class LoginResponse(BaseModel):
    """JWT token returned on successful login."""

    access_token: str
    token_type: str = "bearer"


class UserInfoResponse(BaseModel):
    """Current authenticated user info."""

    username: str
    role: str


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
