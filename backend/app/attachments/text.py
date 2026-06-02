"""Plain-text attachment strategy."""

from __future__ import annotations

from app.attachments.base import AttachmentContext
from app.attachments.base import AttachmentExtraction
from app.attachments.base import AttachmentStrategy
from app.utils.text_utils import truncate_text

_TEXT_MIME_TYPES = {
    "text/plain",
    "application/octet-stream",
}
_TEXT_SUFFIXES = {".txt"}


class TextAttachmentStrategy(AttachmentStrategy):
    """Read user-uploaded plain-text files."""

    def matches(self, context: AttachmentContext) -> bool:
        suffix = context.stored_path.suffix.lower()
        return context.mime_type in _TEXT_MIME_TYPES or suffix in _TEXT_SUFFIXES

    def extract(self, context: AttachmentContext) -> AttachmentExtraction:
        text = _read_text_file(context.stored_path)
        summary = truncate_text(
            text or f"用户上传文本文件《{context.file_name}》。", limit=240
        )
        return AttachmentExtraction(
            kind="text",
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
                    f"用户上传的文本文件《{extraction.file_name}》内容如下：\n"
                    f"{extraction.extracted_text}"
                ),
            }
        return {
            "type": "text",
            "text": f"用户上传了文本文件《{extraction.file_name}》。",
        }


def _read_text_file(path) -> str:
    """Read a text-like attachment with common Windows encodings."""

    for encoding in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            return path.read_text(encoding=encoding).strip()
        except UnicodeError:
            continue
    return path.read_text(encoding="utf-8", errors="ignore").strip()
