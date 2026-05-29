"""Tests for attachment storage cleanup behavior."""

from datetime import datetime, timezone
import io
from pathlib import Path
import pytest
import sys
from uuid import uuid4
import zipfile

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import Settings
from app.models.schemas import ChatAttachment
from app.models.schemas import ChatAttachmentRef
from app.persistence.attachment_store import AttachmentStore
from app.persistence.conversation_store import ConversationStore
from app.services.attachment_service import AttachmentService, UploadAttachmentInput


def test_attachment_service_deletes_conversation_files(tmp_path) -> None:
    """Remove stored files and their empty attachment directories."""

    conversation_id = f"conv-{uuid4()}"
    attachment_id = f"att-{uuid4()}"
    config = Settings(
        _env_file=None,
        APP_SQLITE_PATH=tmp_path / "state" / "knowcarp.sqlite3",
        ATTACHMENTS_DIR=tmp_path / "attachments",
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
    assert [item.attachment.attachment_id for item in attachment_files] == [
        attachment_id
    ]

    service.delete_attachment_files(attachment_files)

    assert not stored_path.exists()
    assert not stored_path.parent.exists()


def test_attachment_service_releases_only_unlinked_attachments(tmp_path) -> None:
    """Delete orphaned uploads without touching already linked attachments."""

    conversation_id = f"conv-{uuid4()}"
    linked_attachment_id = f"att-{uuid4()}"
    orphan_attachment_id = f"att-{uuid4()}"
    config = Settings(
        _env_file=None,
        APP_SQLITE_PATH=tmp_path / "state" / "knowcarp.sqlite3",
        ATTACHMENTS_DIR=tmp_path / "attachments",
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

    linked_path = config.attachments_dir / linked_attachment_id / "linked.txt"
    linked_path.parent.mkdir(parents=True, exist_ok=True)
    linked_path.write_text("linked", encoding="utf-8")
    orphan_path = config.attachments_dir / orphan_attachment_id / "orphan.txt"
    orphan_path.parent.mkdir(parents=True, exist_ok=True)
    orphan_path.write_text("orphan", encoding="utf-8")

    store.save_attachment(
        attachment=ChatAttachment(
            attachment_id=linked_attachment_id,
            kind="text",
            mime_type="text/plain",
            file_name="linked.txt",
            file_size=6,
            summary="已绑定附件",
            extracted_text="linked",
            created_at=created_at,
        ),
        stored_path=linked_path,
        user_id="user-1",
    )
    store.save_attachment(
        attachment=ChatAttachment(
            attachment_id=orphan_attachment_id,
            kind="text",
            mime_type="text/plain",
            file_name="orphan.txt",
            file_size=6,
            summary="未绑定附件",
            extracted_text="orphan",
            created_at=created_at,
        ),
        stored_path=orphan_path,
        user_id="user-1",
    )
    store.link_attachments(
        [linked_attachment_id],
        conversation_id=conversation_id,
        message_id="msg-1",
        user_id="user-1",
        linked_at=created_at,
    )

    service.release_unlinked_attachments(
        [
            ChatAttachmentRef(attachment_id=linked_attachment_id),
            ChatAttachmentRef(attachment_id=orphan_attachment_id),
        ],
        user_id="user-1",
    )

    assert linked_path.exists()
    assert not orphan_path.exists()
    remaining = store.get_attachment_records(
        [linked_attachment_id, orphan_attachment_id],
        user_id="user-1",
    )
    assert [record.attachment.attachment_id for record in remaining] == [
        linked_attachment_id
    ]


def test_attachment_service_upload_cleans_stale_unlinked_attachments(
    tmp_path,
) -> None:
    """Remove expired orphan uploads before accepting new files."""

    stale_created_at = datetime(2026, 5, 28, tzinfo=timezone.utc)
    fresh_created_at = datetime(2026, 5, 30, 11, tzinfo=timezone.utc)
    now = datetime(2026, 5, 30, 12, tzinfo=timezone.utc)
    stale_attachment_id = f"att-{uuid4()}"
    fresh_attachment_id = f"att-{uuid4()}"
    config = Settings(
        _env_file=None,
        APP_SQLITE_PATH=tmp_path / "state" / "knowcarp.sqlite3",
        ATTACHMENTS_DIR=tmp_path / "attachments",
        ATTACHMENT_UNLINKED_TTL_HOURS=24,
    )
    store = AttachmentStore(config)
    service = AttachmentService(
        config=config,
        attachment_store_=store,
        clock=lambda: now,
    )

    stale_path = config.attachments_dir / stale_attachment_id / "stale.txt"
    stale_path.parent.mkdir(parents=True, exist_ok=True)
    stale_path.write_text("stale", encoding="utf-8")
    fresh_path = config.attachments_dir / fresh_attachment_id / "fresh.txt"
    fresh_path.parent.mkdir(parents=True, exist_ok=True)
    fresh_path.write_text("fresh", encoding="utf-8")

    store.save_attachment(
        attachment=ChatAttachment(
            attachment_id=stale_attachment_id,
            kind="text",
            mime_type="text/plain",
            file_name="stale.txt",
            file_size=5,
            summary="陈旧附件",
            extracted_text="stale",
            created_at=stale_created_at,
        ),
        stored_path=stale_path,
        user_id="user-1",
    )
    store.save_attachment(
        attachment=ChatAttachment(
            attachment_id=fresh_attachment_id,
            kind="text",
            mime_type="text/plain",
            file_name="fresh.txt",
            file_size=5,
            summary="新附件",
            extracted_text="fresh",
            created_at=fresh_created_at,
        ),
        stored_path=fresh_path,
        user_id="user-1",
    )

    uploaded = service.upload_files(
        [
            UploadAttachmentInput(
                file_name="new.txt",
                mime_type="text/plain",
                content=b"new attachment",
            )
        ],
        user_id="user-1",
    )

    assert len(uploaded) == 1
    assert not stale_path.exists()
    assert fresh_path.exists()
    stale_records = store.get_attachment_records([stale_attachment_id], user_id="user-1")
    fresh_records = store.get_attachment_records([fresh_attachment_id], user_id="user-1")
    assert stale_records == []
    assert [record.attachment.attachment_id for record in fresh_records] == [
        fresh_attachment_id
    ]


def test_attachment_service_rolls_back_batch_when_later_file_fails(
    tmp_path,
) -> None:
    """One failed file should roll back earlier successful uploads in the batch."""

    config = Settings(
        _env_file=None,
        APP_SQLITE_PATH=tmp_path / "state" / "knowcarp.sqlite3",
        ATTACHMENTS_DIR=tmp_path / "attachments",
    )
    store = AttachmentStore(config)
    service = AttachmentService(config=config, attachment_store_=store)

    with pytest.raises(RuntimeError, match="broken.pdf"):
        service.upload_files(
            [
                UploadAttachmentInput(
                    file_name="guide.txt",
                    mime_type="text/plain",
                    content=b"hello world",
                ),
                UploadAttachmentInput(
                    file_name="broken.pdf",
                    mime_type="application/pdf",
                    content=b"not-a-real-pdf",
                ),
            ],
            user_id="user-1",
        )

    assert not any(path.is_file() for path in config.attachments_dir.rglob("*"))
    with store._connect() as connection:
        row = connection.execute(
            "SELECT COUNT(*) AS count FROM chat_attachments"
        ).fetchone()
    assert int(row["count"]) == 0


def test_attachment_service_uploads_docx_and_extracts_text(tmp_path) -> None:
        """Accept DOCX uploads and expose extracted text for chat use."""

        config = Settings(
                _env_file=None,
            APP_SQLITE_PATH=tmp_path / "state" / "knowcarp.sqlite3",
            ATTACHMENTS_DIR=tmp_path / "attachments",
        )
        store = AttachmentStore(config)
        service = AttachmentService(config=config, attachment_store_=store)

        attachments = service.upload_files(
                [
                        UploadAttachmentInput(
                                file_name="guide.docx",
                                mime_type=(
                                        "application/vnd.openxmlformats-officedocument"
                                        ".wordprocessingml.document"
                                ),
                                content=_build_minimal_docx_bytes("宿舍门禁时间为 23:30。"),
                        )
                ],
                user_id="user-1",
        )

        assert len(attachments) == 1
        assert attachments[0].kind == "docx"
        assert attachments[0].mime_type == (
                "application/vnd.openxmlformats-officedocument"
                ".wordprocessingml.document"
        )
        assert "宿舍门禁时间为 23:30。" in attachments[0].extracted_text


def _build_minimal_docx_bytes(text: str) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
                archive.writestr(
                        "[Content_Types].xml",
                        """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
    <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
    <Default Extension="xml" ContentType="application/xml"/>
    <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>""",
                )
                archive.writestr(
                        "_rels/.rels",
                        """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
    <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>""",
                )
                archive.writestr(
                        "word/document.xml",
                        f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
    <w:body>
        <w:p>
            <w:r>
                <w:t>{text}</w:t>
            </w:r>
        </w:p>
    </w:body>
</w:document>""",
                )
        return buffer.getvalue()
