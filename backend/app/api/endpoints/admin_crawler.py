"""Admin crawler management: trigger, status, logs, sources."""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.api.dependencies import get_current_admin
from app.persistence.user_store import UserRow
from app.services.crawler_service import (
    clear_logs,
    get_crawler_status,
    get_schedule,
    list_history,
    list_logs,
    list_sources,
    read_log,
    read_log_bytes,
    read_manifest,
    reset_source_manifest,
    start_crawl_background,
    start_single_source,
    stop_crawl,
    update_schedule,
)

router = APIRouter(prefix="/admin/crawler", tags=["admin-crawler"])


@router.post("/run", summary="启动爬虫增量采集")
def run_crawl(admin: UserRow = Depends(get_current_admin)) -> dict:
    """Trigger an incremental crawl across all configured sources.

    Returns immediately; crawl runs in the background.
    """
    result = start_crawl_background()
    if result == "already_running":
        raise HTTPException(409, "爬虫正在运行中，请等待完成后再启动。")
    return {"status": "started"}


@router.post("/stop", summary="停止正在运行的爬虫")
def stop_crawl_endpoint(admin: UserRow = Depends(get_current_admin)) -> dict:
    """Request the running crawl to stop at the next check-point."""
    result = stop_crawl()
    if result == "not_running":
        raise HTTPException(409, "当前没有正在运行的爬虫。")
    return {"status": "stopping"}


@router.get("/status", summary="爬虫运行状态")
def crawler_status(admin: UserRow = Depends(get_current_admin)) -> dict:
    """Current crawl run state + manifest summary."""
    status = get_crawler_status()
    snap = status.snapshot()
    manifest = read_manifest()
    snap["manifest_updated_at"] = manifest.get("updated_at", "") if manifest else ""
    snap["sources_count"] = len(manifest.get("sources", {})) if manifest else 0
    total_articles = 0
    if manifest:
        for s in manifest.get("sources", {}).values():
            total_articles += s.get("articles_count", 0)
    snap["total_articles"] = total_articles
    return snap


@router.get("/sources", summary="爬虫来源列表")
def crawler_sources(admin: UserRow = Depends(get_current_admin)) -> list[dict]:
    """All crawl sources with their state from the manifest."""
    return list_sources()


@router.post("/sources/{source_name}/run", summary="单源重爬")
def run_single_source(
    source_name: str,
    reset: bool = False,
    admin: UserRow = Depends(get_current_admin),
) -> dict:
    """Trigger a single-source crawl (optionally reset its manifest first)."""
    result = start_single_source(source_name, reset=reset)
    if result == "already_running":
        raise HTTPException(409, "爬虫正在运行中，请等待完成后再启动。")
    if result == "unknown_source":
        raise HTTPException(404, f"未知来源: {source_name}")
    return {"status": "started"}


@router.delete("/sources/{source_name}", summary="重置来源采集记录")
def reset_source(source_name: str, admin: UserRow = Depends(get_current_admin)) -> dict:
    """Clear a source's crawl history so next crawl is a full re-crawl."""
    ok = reset_source_manifest(source_name)
    if not ok:
        raise HTTPException(404, f"来源不在 manifest 中或已为空: {source_name}")
    return {"ok": True}


@router.get("/logs", summary="爬虫日志文件列表")
def crawler_logs(admin: UserRow = Depends(get_current_admin)) -> list[dict]:
    """Available crawl log files, newest first."""
    return list_logs()


@router.get("/logs/{filename}", summary="爬虫日志内容")
def crawler_log_detail(
    filename: str,
    lines: int = 200,
    download: bool = Query(False, description="Set true to download the file"),
    admin: UserRow = Depends(get_current_admin),
):
    """Read a crawl log file (last N lines), or download the full file."""
    if download:
        try:
            raw = read_log_bytes(filename)
        except FileNotFoundError:
            raise HTTPException(404, f"日志文件不存在: {filename}")
        return Response(
            content=raw,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    try:
        content = read_log(filename, tail_lines=lines)
    except FileNotFoundError:
        raise HTTPException(404, f"日志文件不存在: {filename}")
    return {"filename": filename, "lines": len(content.splitlines()), "content": content}


@router.delete("/logs", summary="清除所有爬虫日志")
def clear_crawl_logs(admin: UserRow = Depends(get_current_admin)) -> dict:
    """Delete all crawl log files."""
    count = clear_logs()
    return {"deleted": count}


@router.get("/history", summary="爬虫运行历史")
def crawler_history(
    limit: int = Query(20, ge=1, le=100),
    admin: UserRow = Depends(get_current_admin),
) -> list[dict]:
    """Recent crawl run records, newest first."""
    return list_history(limit=limit)


from pydantic import BaseModel


class ScheduleUpdate(BaseModel):
    enabled: bool | None = None
    interval_hours: int | None = None


@router.get("/schedule", summary="定时采集配置")
def crawler_schedule(admin: UserRow = Depends(get_current_admin)) -> dict:
    """Current scheduler configuration."""
    return get_schedule()


@router.put("/schedule", summary="更新定时采集配置")
def update_crawler_schedule(
    body: ScheduleUpdate,
    admin: UserRow = Depends(get_current_admin),
) -> dict:
    """Enable/disable the scheduler or change the interval."""
    try:
        return update_schedule(enabled=body.enabled, interval_hours=body.interval_hours)
    except ValueError as e:
        raise HTTPException(400, str(e))
