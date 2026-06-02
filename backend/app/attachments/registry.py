"""Registry for routing chat attachments to processing strategies."""

from __future__ import annotations

from app.attachments.base import AttachmentContext
from app.attachments.base import AttachmentExtraction
from app.attachments.base import AttachmentStrategy
from app.attachments.base import PreparedAttachment


class AttachmentRegistry:
    """Route one attachment context to the first matching strategy."""

    def __init__(self, strategies: list[AttachmentStrategy]) -> None:
        self._strategies = strategies

    def resolve_strategy(self, context: AttachmentContext) -> AttachmentStrategy:
        """Return the strategy responsible for the given attachment."""

        for strategy in self._strategies:
            if strategy.matches(context):
                return strategy
        raise RuntimeError(
            f"暂不支持的附件类型：{context.file_name} ({context.mime_type})。"
        )

    def extract(self, context: AttachmentContext) -> AttachmentExtraction:
        """Extract normalized text and summary for one attachment."""

        return self.resolve_strategy(context).extract(context)

    def prepare(
        self,
        context: AttachmentContext,
        extraction: AttachmentExtraction,
    ) -> PreparedAttachment:
        """Build the provider-facing content block for one attachment."""

        strategy = self.resolve_strategy(context)
        return PreparedAttachment(
            attachment_id=context.attachment_id,
            kind=extraction.kind,
            mime_type=extraction.mime_type,
            file_name=extraction.file_name,
            file_size=extraction.file_size,
            created_at=context.created_at,
            summary=extraction.summary,
            extracted_text=extraction.extracted_text,
            content_block=strategy.build_content_block(context, extraction),
        )
