"""Knowledge-base management endpoints."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_index_service
from app.config import settings
from app.models.schemas import BuildIndexRequest, BuildIndexResponse
from app.services.index_service import IndexService

router = APIRouter()


@router.post("/knowledge/build-index", response_model=BuildIndexResponse)
def build_index(
    request: BuildIndexRequest,
    index_service: IndexService = Depends(get_index_service),
) -> BuildIndexResponse:
    """Build or rebuild the vector index from a source directory."""

    source_dir = Path(request.data_dir) if request.data_dir else None

    try:
        return index_service.build_index_from_directory(
            source_dir or settings.raw_data_dir,
            reset_index=request.reset_index,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
