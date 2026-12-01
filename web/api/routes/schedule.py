"""
web.api.routes.schedule — Multi-Platform Posting Scheduler API endpoints.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import scheduler, store

router = APIRouter(prefix="/api/schedule", tags=["schedule"])


class ScheduleCreateRequest(BaseModel):
    job_id: str = Field(..., pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    clip_rank: int = Field(..., ge=0)
    clip_filename: Optional[str] = None
    platforms: list[str] = Field(default_factory=lambda: ["youtube", "tiktok", "instagram", "facebook", "threads"])
    scheduled_at: str = Field(..., description="ISO-8601 schedule datetime")
    title: Optional[str] = ""
    captions: dict[str, str] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)


class ScheduleBulkRequest(BaseModel):
    job_id: str = Field(..., pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    clip_ranks: Optional[list[int]] = None
    platforms: list[str] = Field(default_factory=lambda: ["youtube", "tiktok", "instagram", "facebook", "threads"])
    start_at: str = Field(..., description="ISO-8601 datetime for the first scheduled post")
    interval_hours: int = Field(24, ge=1, le=168)


class ScheduleUpdateRequest(BaseModel):
    platforms: Optional[list[str]] = None
    scheduled_at: Optional[str] = None
    title: Optional[str] = None
    captions: Optional[dict[str, str]] = None
    status: Optional[str] = None


class SchedulePublishRequest(BaseModel):
    dry_run: bool = False


@router.get("")
async def list_schedule(
    job_id: Optional[str] = None,
    platform: Optional[str] = None,
    status: Optional[str] = None,
) -> dict:
    posts = scheduler.list_scheduled_posts(job_id=job_id, platform=platform, status=status)
    return {
        "posts": posts,
        "total": len(posts),
        "platforms": list(scheduler.SUPPORTED_PLATFORMS),
    }


@router.post("", status_code=201)
async def create_schedule(req: ScheduleCreateRequest) -> dict:
    job = store.get_job(req.job_id)
    clip_filename = req.clip_filename
    title = req.title or ""
    captions = dict(req.captions or {})
    tags = list(req.tags or [])

    if job is not None:
        raw_clips = [c.model_dump() if hasattr(c, "model_dump") else dict(c) for c in job.get("clips", [])]
        matched = next((c for c in raw_clips if int(c.get("rank", -1)) == req.clip_rank), None)
        if matched:
            if not clip_filename:
                clip_filename = matched.get("filename", "")
            if not title:
                title = matched.get("title") or matched.get("title_en") or ""
            meta = matched.get("metadata") or {}
            pc = meta.get("platform_captions") or {}
            for pl in scheduler.SUPPORTED_PLATFORMS:
                if pl not in captions and pl in pc:
                    val = pc[pl]
                    captions[pl] = val.get("caption", "") if isinstance(val, dict) else str(val or "")
            if not tags:
                tags = meta.get("youtube_tags_final") or []

    if not clip_filename:
        raise HTTPException(status_code=400, detail="clip_filename diperlukan jika klip belum ditemukan pada job.")

    try:
        return scheduler.create_scheduled_post(
            job_id=req.job_id,
            clip_rank=req.clip_rank,
            clip_filename=clip_filename,
            platforms=req.platforms,
            scheduled_at=req.scheduled_at,
            title=title,
            captions=captions,
            tags=tags,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/bulk", status_code=201)
async def create_bulk_schedule(req: ScheduleBulkRequest) -> dict:
    job = store.get_job(req.job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    clips = [c.model_dump() if hasattr(c, "model_dump") else dict(c) for c in job.get("clips", [])]
    if req.clip_ranks:
        wanted = set(req.clip_ranks)
        clips = [c for c in clips if int(c.get("rank", -1)) in wanted]
    if not clips:
        raise HTTPException(status_code=400, detail="Tidak ada klip yang tersedia untuk dijadwalkan.")

    try:
        created = scheduler.create_bulk_daily_schedule(
            job_id=req.job_id,
            clips=clips,
            platforms=req.platforms,
            start_at=req.start_at,
            interval_hours=req.interval_hours,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"posts": created, "total": len(created)}


@router.patch("/{post_id}")
async def patch_schedule(post_id: str, req: ScheduleUpdateRequest) -> dict:
    try:
        updated = scheduler.update_scheduled_post(post_id, req.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Scheduled post not found")
    return updated


@router.delete("/{post_id}")
async def remove_schedule(post_id: str) -> dict:
    if not scheduler.delete_scheduled_post(post_id):
        raise HTTPException(status_code=404, detail="Scheduled post not found")
    return {"message": "Jadwal posting dihapus", "id": post_id}


@router.post("/{post_id}/publish")
async def publish_now(post_id: str, req: SchedulePublishRequest | None = None) -> dict:
    dry_run = bool(req.dry_run) if req else False
    updated = scheduler.publish_scheduled_post(post_id, dry_run=dry_run)
    if updated is None:
        raise HTTPException(status_code=404, detail="Scheduled post not found")
    return updated
