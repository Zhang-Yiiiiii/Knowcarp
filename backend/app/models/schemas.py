"""Pydantic request and response schemas for the HTTP API."""

from datetime import datetime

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


class QuestionRequest(BaseModel):
    """Payload for asking a campus question."""

    question: str = Field(min_length=2, max_length=500)
    user_id: str | None = Field(default=None, max_length=100)


class QuestionResponse(BaseModel):
    """Answer payload returned by the QA endpoint."""

    question: str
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
