"""Chat message, conversation, and streaming endpoints."""

import json
from collections.abc import Iterator

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from fastapi.responses import StreamingResponse

from app.agent.campus_agent import CampusAgent
from app.api.dependencies import get_attachment_service, get_campus_agent
from app.models.schemas import (
    AttachmentUploadItem,
    AttachmentUploadResponse,
    ChatRequest,
    ChatResponse,
    ChatStreamEvent,
    ConversationListResponse,
    ConversationMessagesResponse,
)
from app.services.attachment_service import AttachmentService, UploadAttachmentInput

router = APIRouter()


@router.post(
    "/chat/attachments",
    response_model=AttachmentUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_chat_attachments(
    files: list[UploadFile] = File(...),
    user_id: str | None = Form(default=None, max_length=100),
    attachment_service: AttachmentService = Depends(get_attachment_service),
) -> AttachmentUploadResponse:
    """Upload one or more attachments for a later chat message."""

    try:
        attachments = attachment_service.upload_files(
            [
                UploadAttachmentInput(
                    file_name=file.filename or "attachment",
                    mime_type=file.content_type,
                    content=await file.read(),
                )
                for file in files
            ],
            user_id=user_id,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return AttachmentUploadResponse(
        items=[
            AttachmentUploadItem(attachment=attachment) for attachment in attachments
        ]
    )


@router.get("/chat/attachments/{attachment_id}/content")
def get_chat_attachment_content(
    attachment_id: str,
    user_id: str | None = Query(default=None, max_length=100),
    attachment_service: AttachmentService = Depends(get_attachment_service),
) -> FileResponse:
    """Return one stored chat attachment for preview or download."""

    try:
        attachment_file = attachment_service.get_attachment_file(
            attachment_id,
            user_id=user_id,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    disposition = "inline"
    if attachment_file.attachment.kind != "image":
        disposition = "attachment"

    return FileResponse(
        attachment_file.stored_path,
        media_type=attachment_file.attachment.mime_type,
        filename=attachment_file.attachment.file_name,
        content_disposition_type=disposition,
    )


@router.post("/chat/messages", response_model=ChatResponse)
def create_chat_message(
    request: ChatRequest,
    agent: CampusAgent = Depends(get_campus_agent),
) -> ChatResponse:
    """Create one assistant message for the incoming chat request."""

    if request.stream:
        raise HTTPException(
            status_code=400,
            detail="流式输出请调用 /chat/messages/stream。",
        )

    try:
        return agent.chat(request)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/chat/messages/stream")
def stream_chat_message(
    request: ChatRequest,
    agent: CampusAgent = Depends(get_campus_agent),
) -> StreamingResponse:
    """Stream one assistant message as Server-Sent Events."""

    stream_request = request.model_copy(update={"stream": True})
    return StreamingResponse(
        _serialize_chat_events(agent.stream_chat(stream_request)),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/chat/conversations", response_model=ConversationListResponse)
def list_chat_conversations(
    user_id: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=20, ge=1, le=100),
    q: str | None = Query(default=None, max_length=200),
    agent: CampusAgent = Depends(get_campus_agent),
) -> ConversationListResponse:
    """Return persisted conversation summaries for the frontend."""

    return agent.list_conversations(limit=limit, user_id=user_id, query=q)


@router.get(
    "/chat/conversations/{conversation_id}/messages",
    response_model=ConversationMessagesResponse,
)
def get_chat_conversation_messages(
    conversation_id: str,
    user_id: str | None = Query(default=None, max_length=100),
    agent: CampusAgent = Depends(get_campus_agent),
) -> ConversationMessagesResponse:
    """Return one conversation and its full persisted message history."""

    try:
        return agent.get_conversation_messages(conversation_id, user_id=user_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete(
    "/chat/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_chat_conversation(
    conversation_id: str,
    user_id: str | None = Query(default=None, max_length=100),
    agent: CampusAgent = Depends(get_campus_agent),
) -> Response:
    """Delete one persisted conversation owned by the current user."""

    try:
        agent.delete_conversation(conversation_id, user_id=user_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _serialize_chat_events(events: Iterator[ChatStreamEvent]) -> Iterator[str]:
    """Convert structured chat events into SSE payload chunks."""

    for event in events:
        payload = json.dumps(event.data, ensure_ascii=False)
        yield f"event: {event.event}\ndata: {payload}\n\n"
