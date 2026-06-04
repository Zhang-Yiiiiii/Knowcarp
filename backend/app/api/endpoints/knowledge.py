"""Knowledge-base management endpoints."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_current_admin, get_index_service, get_knowledge_ingestor
from app.persistence.user_store import UserRow
from app.config import settings
from app.models.schemas import BuildIndexRequest, BuildIndexResponse
from app.services.index_service import IndexService

router = APIRouter()


@router.post("/knowledge/build-index", response_model=BuildIndexResponse)
def build_index(
    request: BuildIndexRequest,
    _admin: UserRow = Depends(get_current_admin),
    index_service: IndexService = Depends(get_index_service),
    ingestor=Depends(get_knowledge_ingestor),
) -> BuildIndexResponse:
    """Build or rebuild the vector index from a source directory.

    全量 rebuild 会把 SQLite 里 status=approved 的知识条目（管理员新增 + 帖子审核
    入库）作为 extra_documents 合并进来，保证 rebuild 不丢这些条目（SQLite 是真相源）。
    """

    source_dir = Path(request.data_dir) if request.data_dir else None

    try:
        return index_service.build_index_from_directory(
            source_dir or settings.raw_data_dir,
            reset_index=request.reset_index,
            extra_documents=ingestor.approved_documents(),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
