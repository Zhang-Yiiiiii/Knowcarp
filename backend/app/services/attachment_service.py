"""Attachment upload, processing, and lookup services for chat."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
import mimetypes

from app.attachments.base import AttachmentContext
from app.attachments.base import AttachmentExtraction
from app.attachments.base import PreparedAttachment
from app.attachments.docx import DocxAttachmentStrategy
from app.attachments.image import ImageAttachmentStrategy
from app.attachments.markdown import MarkdownAttachmentStrategy
from app.attachments.pdf import PdfAttachmentStrategy
from app.attachments.registry import AttachmentRegistry
from app.attachments.text import TextAttachmentStrategy
from app.config import Settings, settings
from app.models.schemas import ChatAttachment
from app.models.schemas import ChatAttachmentRef
from app.persistence.attachment_store import AttachmentStore, attachment_store
from app.utils.time_utils import utc_now


@dataclass(frozen=True)
class UploadAttachmentInput:
    """In-memory payload for one uploaded attachment."""

    file_name: str
    mime_type: str | None
    content: bytes


@dataclass(frozen=True)
class StoredAttachmentFile:
    """One stored attachment file resolved for frontend rendering."""

    attachment: ChatAttachment
    stored_path: Path


_ALLOWED_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "image/gif",
    "image/jpeg",
    "image/png",
    "image/webp",
    "text/markdown",
    "text/plain",
}


class AttachmentService:
    """Store, process, and resolve chat attachments."""

    def __init__(
        self,
        config: Settings = settings,
        attachment_store_: AttachmentStore = attachment_store,
        registry: AttachmentRegistry | None = None,
        clock=utc_now,
    ) -> None:
        self._config = config
        self._attachment_store = attachment_store_
        self._registry = registry or AttachmentRegistry(
            [
                PdfAttachmentStrategy(),
                DocxAttachmentStrategy(),
                MarkdownAttachmentStrategy(),
                TextAttachmentStrategy(),
                ImageAttachmentStrategy(),
            ]
        )
        self._clock = clock

    def upload_files(
        self,
        files: list[UploadAttachmentInput],
        *,
        user_id: str | None,
    ) -> list[ChatAttachment]:
        """Persist uploaded files and return their attachment metadata."""

        if not files:
            raise RuntimeError("请至少上传一个附件。")
        if len(files) > self._config.attachment_max_files_per_message:
            raise RuntimeError(
                f"单条消息最多上传 {self._config.attachment_max_files_per_message} 个附件。"
            )

        self.cleanup_stale_unlinked_attachments()

        attachments: list[ChatAttachment] = []
        try:
            for file in files:
                attachments.append(self._upload_one_file(file, user_id=user_id))
        except Exception:
            self.release_unlinked_attachments(
                [
                    ChatAttachmentRef(attachment_id=attachment.attachment_id)
                    for attachment in attachments
                ],
                user_id=user_id,
            )
            raise
        return attachments

    def resolve_attachments(
        self,
        attachment_refs: list[ChatAttachmentRef],
        *,
        user_id: str | None,
    ) -> list[PreparedAttachment]:
        """Load stored attachments and build provider-ready content blocks."""

        attachment_ids = [ref.attachment_id for ref in attachment_refs]
        records = self._attachment_store.get_attachment_records(
            attachment_ids,
            user_id=user_id,
        )
        if len(records) != len(attachment_ids):
            raise RuntimeError("存在无效或无权访问的附件引用。")

        prepared: list[PreparedAttachment] = []
        for record in records:
            context = AttachmentContext(
                attachment_id=record.attachment.attachment_id,
                file_name=record.attachment.file_name,
                mime_type=record.attachment.mime_type,
                file_size=record.attachment.file_size,
                stored_path=record.stored_path,
                created_at=record.attachment.created_at,
            )
            extraction = AttachmentExtraction(
                kind=record.attachment.kind,
                mime_type=record.attachment.mime_type,
                file_name=record.attachment.file_name,
                file_size=record.attachment.file_size,
                summary=record.attachment.summary,
                extracted_text=record.attachment.extracted_text,
            )
            prepared.append(self._registry.prepare(context, extraction))
        return prepared

    def link_attachments(
        self,
        attachment_refs: list[ChatAttachmentRef],
        *,
        conversation_id: str,
        message_id: str,
        user_id: str | None,
    ) -> list[ChatAttachment]:
        """Bind uploaded attachments to the persisted user message."""

        return self._attachment_store.link_attachments(
            [ref.attachment_id for ref in attachment_refs],
            conversation_id=conversation_id,
            message_id=message_id,
            user_id=user_id,
            linked_at=self._clock(),
        )

    def list_message_attachments(self, message_id: str) -> list[ChatAttachment]:
        """Return all attachments linked to one persisted message."""

        return self._attachment_store.list_message_attachments(message_id)

    def list_conversation_attachment_files(
        self,
        conversation_id: str,
        *,
        user_id: str | None,
    ) -> list[StoredAttachmentFile]:
        """Return stored files currently linked to one conversation."""

        records = self._attachment_store.list_conversation_attachment_records(
            conversation_id,
            user_id=user_id,
        )
        return [
            StoredAttachmentFile(
                attachment=record.attachment,
                stored_path=record.stored_path,
            )
            for record in records
        ]

    def delete_attachment_files(
        self,
        attachment_files: list[StoredAttachmentFile],
    ) -> None:
        """Best-effort cleanup for stored attachment files after deletion."""

        for attachment_file in attachment_files:
            self._delete_one_file(attachment_file.stored_path)

    def release_unlinked_attachments(
        self,
        attachment_refs: list[ChatAttachmentRef],
        *,
        user_id: str | None,
    ) -> None:
        """Delete still-unlinked attachments after one failed chat attempt."""

        records = self._attachment_store.delete_unlinked_attachments(
            [ref.attachment_id for ref in attachment_refs],
            user_id=user_id,
        )
        for record in records:
            self._delete_one_file(record.stored_path)

    def cleanup_stale_unlinked_attachments(self) -> int:
        """Best-effort cleanup for old attachments never linked to a message."""

        ttl_hours = self._config.attachment_unlinked_ttl_hours
        if ttl_hours <= 0:
            return 0

        records = self._attachment_store.delete_stale_unlinked_attachments(
            created_before=self._clock() - timedelta(hours=ttl_hours)
        )
        for record in records:
            self._delete_one_file(record.stored_path)
        return len(records)

    @property
    def attachment_store(self) -> AttachmentStore:
        """Expose the attachment persistence adapter for transaction-scoped writes."""

        return self._attachment_store

    def get_attachment_file(
        self,
        attachment_id: str,
        *,
        user_id: str | None,
    ) -> StoredAttachmentFile:
        """Return one stored attachment file for preview or download."""

        records = self._attachment_store.get_attachment_records(
            [attachment_id],
            user_id=user_id,
        )
        if len(records) != 1:
            raise RuntimeError("附件不存在或无权访问。")

        record = records[0]
        if not record.stored_path.is_file():
            raise RuntimeError("附件文件不存在。")

        return StoredAttachmentFile(
            attachment=record.attachment,
            stored_path=record.stored_path,
        )

    def _upload_one_file(
        self,
        file: UploadAttachmentInput,
        *,
        user_id: str | None,
    ) -> ChatAttachment:
        file_name = _sanitize_file_name(file.file_name)
        if not file_name:
            raise RuntimeError("附件文件名不能为空。")
        if len(file.content) > self._config.attachment_max_file_size_bytes:
            raise RuntimeError(
                f"附件 {file_name} 超过单文件大小限制 {self._config.attachment_max_file_size_mb}MB。"
            )

        attachment_id = str(uuid4())
        created_at = self._clock()
        mime_type = _normalize_mime_type(file_name, file.mime_type)
        if mime_type not in _ALLOWED_MIME_TYPES:
            raise RuntimeError(f"暂不支持的附件类型：{file_name} ({mime_type})。")

        stored_path = self._build_storage_path(attachment_id, file_name)
        stored_path.parent.mkdir(parents=True, exist_ok=True)
        stored_path.write_bytes(file.content)
        context = AttachmentContext(
            attachment_id=attachment_id,
            file_name=file_name,
            mime_type=mime_type,
            file_size=len(file.content),
            stored_path=stored_path,
            created_at=created_at,
        )

        try:
            extraction = self._registry.extract(context)
            attachment = ChatAttachment(
                attachment_id=attachment_id,
                kind=extraction.kind,
                mime_type=extraction.mime_type,
                file_name=file_name,
                file_size=len(file.content),
                summary=extraction.summary,
                extracted_text=extraction.extracted_text,
                created_at=created_at,
            )
            return self._attachment_store.save_attachment(
                attachment=attachment,
                stored_path=stored_path,
                user_id=user_id,
            )
        except Exception:
            self._delete_one_file(stored_path)
            raise

    def _build_storage_path(self, attachment_id: str, file_name: str) -> Path:
        return self._config.attachments_dir / attachment_id / file_name

    def _delete_one_file(self, stored_path: Path) -> None:
        try:
            stored_path.unlink(missing_ok=True)
        except OSError:
            return

        self._cleanup_empty_storage_dirs(stored_path.parent)

    def _cleanup_empty_storage_dirs(self, directory: Path) -> None:
        attachments_root = self._config.attachments_dir.resolve(strict=False)
        current = directory.resolve(strict=False)

        while True:
            try:
                current.relative_to(attachments_root)
            except ValueError:
                return

            if current == attachments_root:
                return

            try:
                current.rmdir()
            except OSError:
                return
            current = current.parent


attachment_service = AttachmentService()


def _sanitize_file_name(file_name: str) -> str:
    """Drop directory components from untrusted upload names."""

    return Path(file_name).name.strip()


def _normalize_mime_type(file_name: str, mime_type: str | None) -> str:
    """Resolve one stable MIME type from upload metadata and suffix."""

    normalized = (mime_type or "").strip().lower()
    if normalized and normalized != "application/octet-stream":
        return normalized

    guessed_type, _ = mimetypes.guess_type(file_name)
    if guessed_type:
        return guessed_type.lower()
    if file_name.lower().endswith((".md", ".markdown")):
        return "text/markdown"
    if file_name.lower().endswith(".txt"):
        return "text/plain"
    if file_name.lower().endswith(".docx"):
        return (
            "application/vnd.openxmlformats-officedocument" ".wordprocessingml.document"
        )
    return "application/octet-stream"
