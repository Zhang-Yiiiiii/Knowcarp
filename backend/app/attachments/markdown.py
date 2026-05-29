"""Markdown attachment strategy."""

from __future__ import annotations

from app.attachments.base import AttachmentContext
from app.attachments.base import AttachmentExtraction
from app.attachments.base import AttachmentStrategy
from app.attachments.text import _read_text_file
from app.utils.text_utils import truncate_text

_MARKDOWN_MIME_TYPES = {
    "text/markdown",
    "text/x-markdown",
}
_MARKDOWN_SUFFIXES = {".md", ".markdown"}


class MarkdownAttachmentStrategy(AttachmentStrategy):
    """Read user-uploaded markdown files as plain text content."""

    def matches(self, context: AttachmentContext) -> bool:
        suffix = context.stored_path.suffix.lower()
        return context.mime_type in _MARKDOWN_MIME_TYPES or suffix in _MARKDOWN_SUFFIXES

    def extract(self, context: AttachmentContext) -> AttachmentExtraction:
        text = _read_text_file(context.stored_path)
        summary = truncate_text(
            text or f"用户上传 Markdown 文件《{context.file_name}》。", limit=240
        )
        return AttachmentExtraction(
            kind="markdown",
            mime_type=context.mime_type,
            file_name=context.file_name,
            file_size=context.file_size,
            summary=summary,
            extracted_text=text,
        )

    def build_content_block(
        self,
        context: AttachmentContext,
        extraction: AttachmentExtraction,
    ) -> dict[str, str]:
        del context
        if extraction.extracted_text:
            return {
                "type": "text",
                "text": (
                    f"用户上传的 Markdown 文件《{extraction.file_name}》内容如下：\n"
                    f"{extraction.extracted_text}"
                ),
            }
        return {
            "type": "text",
            "text": f"用户上传了 Markdown 文件《{extraction.file_name}》。",
        }
