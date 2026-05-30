"""Core abstractions for chat attachment processing."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app.models.schemas import AttachmentKind


@dataclass(frozen=True)
class AttachmentContext:
    """Filesystem-backed context for one uploaded attachment."""

    attachment_id: str
    file_name: str
    mime_type: str
    file_size: int
    stored_path: Path
    created_at: datetime


@dataclass(frozen=True)
class AttachmentExtraction:
    """Normalized text and summary extracted from one attachment."""

    kind: AttachmentKind
    mime_type: str
    file_name: str
    file_size: int
    summary: str
    extracted_text: str


@dataclass(frozen=True)
class PreparedAttachment:
    """Attachment metadata and provider-ready content for one chat turn."""

    attachment_id: str
    kind: AttachmentKind
    mime_type: str
    file_name: str
    file_size: int
    created_at: datetime
    summary: str
    extracted_text: str
    content_block: dict[str, Any] | None = None


class AttachmentStrategy(ABC):
    """Process one uploaded attachment type."""

    @abstractmethod
    def matches(self, context: AttachmentContext) -> bool:
        """Return whether the strategy can handle the given attachment."""

    @abstractmethod
    def extract(self, context: AttachmentContext) -> AttachmentExtraction:
        """Extract searchable text and summary from one attachment."""

    def build_content_block(
        self,
        context: AttachmentContext,
        extraction: AttachmentExtraction,
    ) -> dict[str, Any] | None:
        """Build one provider-facing multimodal content block when needed."""

        del context, extraction
        return None
