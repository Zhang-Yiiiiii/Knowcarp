"""Tests for attachment storage cleanup behavior."""

from datetime import datetime, timezone
from pathlib import Path
import sys
from uuid import uuid4

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import Settings
from app.models.schemas import ChatAttachment
from app.persistence.attachment_store import AttachmentStore
from app.persistence.conversation_store import ConversationStore
from app.services.attachment_service import AttachmentService


def test_attachment_service_deletes_conversation_files(tmp_path) -> None:
    """Remove stored files and their empty attachment directories."""

    conversation_id = f"conv-{uuid4()}"
    attachment_id = f"att-{uuid4()}"
    config = Settings(
        _env_file=None,
        app_sqlite_path=tmp_path / "state" / "knowcarp.sqlite3",
        attachments_dir=tmp_path / "attachments",
    )
    store = AttachmentStore(config)
    conversation_store = ConversationStore(config)
    service = AttachmentService(config=config, attachment_store_=store)
    created_at = datetime(2026, 5, 30, tzinfo=timezone.utc)

    conversation_store.save_turn(
        conversation_id=conversation_id,
        user_id="user-1",
        knowledge_base_id="campus_knowledge",
        user_message_id="msg-1",
        user_content="请阅读附件",
        user_created_at=created_at,
        assistant_message_id="msg-2",
        assistant_content="好的。",
        assistant_created_at=created_at,
        mode="rag+llm",
        sources=[],
        title="附件测试",
    )

    stored_path = config.attachments_dir / attachment_id / "guide.txt"
    stored_path.parent.mkdir(parents=True, exist_ok=True)
    stored_path.write_text("hello", encoding="utf-8")

    attachment = ChatAttachment(
        attachment_id=attachment_id,
        kind="text",
        mime_type="text/plain",
        file_name="guide.txt",
        file_size=5,
        summary="测试附件",
        extracted_text="hello",
        created_at=created_at,
    )
    store.save_attachment(
        attachment=attachment,
        stored_path=stored_path,
        user_id="user-1",
    )
    store.link_attachments(
        [attachment_id],
        conversation_id=conversation_id,
        message_id="msg-1",
        user_id="user-1",
        linked_at=created_at,
    )

    attachment_files = service.list_conversation_attachment_files(
        conversation_id,
        user_id="user-1",
    )
    assert [item.attachment.attachment_id for item in attachment_files] == [attachment_id]

    service.delete_attachment_files(attachment_files)

    assert not stored_path.exists()
    assert not stored_path.parent.exists()