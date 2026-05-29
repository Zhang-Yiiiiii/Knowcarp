"""PDF attachment strategy."""

from __future__ import annotations

import base64

from pypdf import PdfReader

from app.attachments.base import AttachmentContext
from app.attachments.base import AttachmentExtraction
from app.attachments.base import AttachmentStrategy
from app.utils.text_utils import truncate_text


class PdfAttachmentStrategy(AttachmentStrategy):
    """Extract searchable text and model input from PDF attachments."""

    def matches(self, context: AttachmentContext) -> bool:
        return (
            context.mime_type == "application/pdf"
            or context.stored_path.suffix.lower() == ".pdf"
        )

    def extract(self, context: AttachmentContext) -> AttachmentExtraction:
        try:
            reader = PdfReader(str(context.stored_path))
            parts: list[str] = []
            for page in reader.pages:
                text = (page.extract_text() or "").strip()
                if text:
                    parts.append(text)
        except Exception as exc:
            raise RuntimeError(
                f"PDF 文件《{context.file_name}》解析失败，请确认文件未损坏。"
            ) from exc

        extracted_text = "\n\n".join(parts).strip()
        summary = truncate_text(
            extracted_text or f"用户上传 PDF 文件《{context.file_name}》。",
            limit=240,
        )
        return AttachmentExtraction(
            kind="pdf",
            mime_type="application/pdf",
            file_name=context.file_name,
            file_size=context.file_size,
            summary=summary,
            extracted_text=extracted_text,
        )

    def build_content_block(
        self,
        context: AttachmentContext,
        extraction: AttachmentExtraction,
    ) -> dict[str, str]:
        del extraction
        encoded = base64.b64encode(context.stored_path.read_bytes()).decode("ascii")
        return {
            "type": "file",
            "base64": encoded,
            "mime_type": "application/pdf",
        }
