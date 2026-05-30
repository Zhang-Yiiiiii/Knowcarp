"""DOCX attachment strategy."""

from __future__ import annotations

import docx2txt

from app.attachments.base import AttachmentContext
from app.attachments.base import AttachmentExtraction
from app.attachments.base import AttachmentStrategy
from app.utils.text_utils import truncate_text

_DOCX_MIME_TYPES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
_DOCX_SUFFIXES = {".docx"}


class DocxAttachmentStrategy(AttachmentStrategy):
    """Read user-uploaded Word documents as plain text content."""

    def matches(self, context: AttachmentContext) -> bool:
        suffix = context.stored_path.suffix.lower()
        return context.mime_type in _DOCX_MIME_TYPES or suffix in _DOCX_SUFFIXES

    def extract(self, context: AttachmentContext) -> AttachmentExtraction:
        try:
            text = docx2txt.process(str(context.stored_path)).strip()
        except Exception as exc:
            raise RuntimeError(
                f"Word 文档《{context.file_name}》解析失败，请确认文件未损坏。"
            ) from exc

        summary = truncate_text(
            text or f"用户上传 Word 文档《{context.file_name}》。",
            limit=240,
        )
        return AttachmentExtraction(
            kind="docx",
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
                    f"用户上传的 Word 文档《{extraction.file_name}》内容如下：\n"
                    f"{extraction.extracted_text}"
                ),
            }
        return {
            "type": "text",
            "text": f"用户上传了 Word 文档《{extraction.file_name}》。",
        }
