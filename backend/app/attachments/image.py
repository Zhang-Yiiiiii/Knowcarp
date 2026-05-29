"""Image attachment strategy."""

from __future__ import annotations

import base64

from app.attachments.base import AttachmentContext
from app.attachments.base import AttachmentExtraction
from app.attachments.base import AttachmentStrategy

_IMAGE_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
}
_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


class ImageAttachmentStrategy(AttachmentStrategy):
    """Prepare user-uploaded images for multimodal chat input."""

    def matches(self, context: AttachmentContext) -> bool:
        suffix = context.stored_path.suffix.lower()
        return context.mime_type in _IMAGE_MIME_TYPES or suffix in _IMAGE_SUFFIXES

    def extract(self, context: AttachmentContext) -> AttachmentExtraction:
        return AttachmentExtraction(
            kind="image",
            mime_type=context.mime_type,
            file_name=context.file_name,
            file_size=context.file_size,
            summary=f"用户上传图片《{context.file_name}》。",
            extracted_text="",
        )

    def build_content_block(
        self,
        context: AttachmentContext,
        extraction: AttachmentExtraction,
    ) -> dict[str, str]:
        encoded = base64.b64encode(context.stored_path.read_bytes()).decode("ascii")
        return {
            "type": "image",
            "base64": encoded,
            "mime_type": extraction.mime_type,
        }
