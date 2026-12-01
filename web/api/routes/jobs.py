"""
web.api.routes.jobs — Job management endpoints.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from datetime import datetime

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..models import (
    ClipHookUpdateRequest,
    JobCreateRequest,
    JobListResponse,
    JobResponse,
    JobReviewSubmitRequest,
    JobStatus,
    ClipDetail,
)
from .. import store
from .. import worker
from .. import config_adapter
from ..readiness import get_readiness

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _job_to_response(job: dict) -> JobResponse:
    """Convert internal job dict to API response model."""
    clips = job.get("clips", [])
    clip_list = []
    for c in clips:
        if isinstance(c, ClipDetail):
            clip_list.append(c)
        elif isinstance(c, dict):
            clip_list.append(ClipDetail(**c))

    progress = job.get("progress")
    if progress and isinstance(progress, dict):
        from ..models import JobProgressEvent
        # Convert timestamp strings back to datetime
        if isinstance(progress.get("timestamp"), str):
            progress["timestamp"] = datetime.fromisoformat(progress["timestamp"])
        progress = JobProgressEvent(**progress)

    return JobResponse(
        id=job["id"],
        status=job.get("status", JobStatus.QUEUED),
        created_at=job.get("created_at", datetime.utcnow()),
        updated_at=job.get("updated_at", datetime.utcnow()),
        url=job.get("url"),
        upload_filename=job.get("upload_filename"),
        source=job.get("source", "youtube"),
        config=job.get("config", {}),
        progress=progress,
        clips=clip_list,
        candidate_clips=job.get("candidate_clips", []),
        ai_meta=job.get("ai_meta"),
        error=job.get("error"),
        cancel_requested=job.get("cancel_requested", False),
        log=job.get("log", []),
    )


@router.post("", status_code=201)
async def create_job(req: JobCreateRequest) -> JobResponse:
    """Create a new clipping job and submit it to the background queue."""
    if not req.url and not req.upload_filename and not req.reuse_job_id:
        raise HTTPException(
            status_code=400,
            detail="Either 'url', 'upload_filename', or 'reuse_job_id' must be provided.",
        )

    if req.url and req.upload_filename:
        raise HTTPException(status_code=400, detail="Provide either a URL or an uploaded video, not both.")
    if req.reuse_job_id and (req.url or req.upload_filename):
        raise HTTPException(status_code=400, detail="Reuse uses the original source; do not also provide a new source.")

    payload = req.model_dump(mode="json")

    reuse_job_id = payload.pop("reuse_job_id", None)
    
    stored_url = req.url
    if reuse_job_id:
        previous = store.get_job(reuse_job_id)
        if previous is None:
            raise HTTPException(status_code=404, detail="Job to reuse was not found.")
        if previous.get("status") not in store.TERMINAL_STATES or worker.is_job_active(reuse_job_id):
            raise HTTPException(status_code=409, detail="Wait for the existing job to stop before reusing it.")
        payload["upload_filename"] = previous.get("upload_filename")
        payload["source"] = previous.get("source", "youtube")
        stored_url = previous.get("url")
        if "load_gemini_json" not in req.model_fields_set:
            payload["load_gemini_json"] = True
        previous_dir = config_adapter.PROJECT_ROOT / "outputs" / reuse_job_id
        if previous_dir.resolve().parent != (config_adapter.PROJECT_ROOT / "outputs").resolve():
            raise HTTPException(status_code=400, detail="Invalid job output directory.")
        if not payload["upload_filename"] and not (previous_dir / "video_asli.mp4").is_file():
            raise HTTPException(status_code=400, detail="Original video is missing. Create a new job from its source URL.")
        if payload["load_gemini_json"] and not (previous_dir / "gemini_response.json").is_file():
            raise HTTPException(status_code=400, detail="Cached AI JSON is missing. Disable Bypass AI to analyze again.")
    elif payload["load_gemini_json"]:
        raise HTTPException(status_code=400, detail="Bypass AI requires an existing job to reuse.")

    if payload.get("upload_filename"):
        try:
            upload_path = config_adapter.resolve_upload_path(payload["upload_filename"])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not Path(upload_path).is_file():
            raise HTTPException(status_code=400, detail="Uploaded video was not found.")

    readiness = await asyncio.to_thread(get_readiness)
    if not readiness["ready"]:
        raise HTTPException(status_code=503, detail="Renderer backend belum siap. Periksa /api/ready.")

    try:
        if reuse_job_id and worker.is_job_active(reuse_job_id):
            raise ValueError("Job is still active")
        job_id = store.create_job(
            url=stored_url,
            upload_filename=payload.get("upload_filename"),
            source=payload["source"],
            config=payload,
            job_id=reuse_job_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    # Submit to background worker
    await worker.submit_job(job_id, payload)

    job = store.get_job(job_id)
    return _job_to_response(job)


@router.get("")
async def list_jobs() -> JobListResponse:
    """List all jobs (newest first)."""
    jobs = store.list_jobs()
    return JobListResponse(
        jobs=[_job_to_response(j) for j in jobs],
        total=len(jobs),
    )


@router.get("/{job_id}")
async def get_job(job_id: str) -> JobResponse:
    """Get job detail."""
    job = store.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return _job_to_response(job)


@router.get("/{job_id}/candidates")
async def get_job_candidates(job_id: str) -> dict:
    """Return candidate clips waiting for Pre-Render Review."""
    job = store.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": job_id,
        "status": job.get("status"),
        "candidates": job.get("candidate_clips", []),
        "total": len(job.get("candidate_clips", [])),
    }


@router.post("/{job_id}/review")
async def submit_job_review(job_id: str, req: JobReviewSubmitRequest) -> JobResponse:
    """Approve/discard/edit candidate clips and trigger rendering of approved clips only."""
    job = store.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.get("status") != JobStatus.AWAITING_REVIEW.value:
        raise HTTPException(status_code=409, detail="Job tidak sedang menunggu review.")
    if worker.is_job_active(job_id):
        raise HTTPException(status_code=409, detail="Worker masih aktif untuk job ini.")

    existing_candidates = job.get("candidate_clips", [])
    by_rank = {int(c.get("rank", idx + 1)): dict(c) for idx, c in enumerate(existing_candidates)}

    approved_clips: list[dict] = []
    updated_candidates: list[dict] = []

    for decision in req.clips:
        base = by_rank.get(decision.rank)
        if base is None:
            continue
        base["approved"] = decision.approved
        if decision.title_indonesia is not None:
            base["title_indonesia"] = decision.title_indonesia
        if decision.title_inggris is not None:
            base["title_inggris"] = decision.title_inggris
            base["youtube_title_final"] = decision.title_inggris
        if decision.start_time is not None:
            base["start_time"] = decision.start_time
        if decision.end_time is not None:
            base["end_time"] = decision.end_time
        if decision.hook_template is not None or decision.hook_template_text is not None:
            tpl = dict(base.get("hook_template_config") or {})
            if decision.hook_template is not None:
                tpl["template"] = decision.hook_template.value
            if decision.hook_template_text is not None:
                tpl["text"] = decision.hook_template_text
            if decision.hook_template_subtitle is not None:
                tpl["subtitle"] = decision.hook_template_subtitle
            if decision.hook_audio_sfx is not None:
                tpl["audio_sfx"] = decision.hook_audio_sfx.value
            if decision.scoreboard_team_a is not None:
                tpl["team_a"] = decision.scoreboard_team_a
            if decision.scoreboard_team_b is not None:
                tpl["team_b"] = decision.scoreboard_team_b
            if decision.scoreboard_score_a is not None:
                tpl["score_a"] = decision.scoreboard_score_a
            if decision.scoreboard_score_b is not None:
                tpl["score_b"] = decision.scoreboard_score_b
            if decision.scoreboard_clock is not None:
                tpl["clock"] = decision.scoreboard_clock
            base["hook_template_config"] = tpl
        updated_candidates.append(base)
        if decision.approved:
            approved_clips.append(base)

    if not approved_clips:
        raise HTTPException(status_code=400, detail="Pilih minimal satu klip untuk dirender.")

    store.update_job(job_id, candidate_clips=updated_candidates, status=JobStatus.QUEUED.value)
    await worker.submit_review_render(job_id, job.get("config", {}), approved_clips)
    return _job_to_response(store.get_job(job_id))


@router.post("/{job_id}/clips/{rank}/hook")
async def update_clip_hook(job_id: str, rank: int, req: ClipHookUpdateRequest) -> JobResponse:
    """Quick Hook Editor: apply or edit a hook template on a single clip and re-render it."""
    job = store.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if worker.is_job_active(job_id):
        raise HTTPException(status_code=409, detail="Tunggu hingga proses render saat ini selesai.")
    if not any(int((c.model_dump() if hasattr(c, "model_dump") else c).get("rank", -1)) == rank for c in job.get("clips", [])):
        raise HTTPException(status_code=404, detail=f"Klip Rank {rank} tidak ditemukan pada job ini.")

    hook_payload = req.model_dump(mode="json")
    store.update_job(job_id, status=JobStatus.QUEUED.value)
    await worker.submit_clip_hook_rerender(job_id, job.get("config", {}), rank, hook_payload)
    return _job_to_response(store.get_job(job_id))


@router.delete("/{job_id}")
async def delete_job(job_id: str) -> dict:
    """Cancel/delete a job."""
    job = store.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    if job.get("status") not in store.TERMINAL_STATES:
        worker.cancel_job(job_id)
        return {
            "message": "Cancellation requested; waiting for the current operation to finish.",
            "id": job_id, "cancel_requested": True,
        }
    if worker.is_job_active(job_id):
        raise HTTPException(status_code=409, detail="The worker is still stopping. Try again shortly.")

    store.delete_job(job_id)
    return {"message": "Job deleted", "id": job_id}


@router.get("/{job_id}/status")
async def job_status_sse(job_id: str):
    """
    Server-Sent Events endpoint for real-time job progress.

    The client connects to this endpoint and receives progress updates
    as SSE events until the job completes or fails.
    """
    job = store.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    async def event_stream():
        last_progress = None
        terminal_states = {
            JobStatus.COMPLETED.value,
            JobStatus.FAILED.value,
            JobStatus.CANCELLED.value,
        }

        while True:
            current_job = store.get_job(job_id)
            if current_job is None:
                yield f"data: {json.dumps({'type': 'deleted'})}\n\n"
                break

            status = current_job.get("status", "")
            progress = current_job.get("progress")

            # Build event data
            progress_data = None
            if progress:
                if hasattr(progress, "model_dump"):
                    progress_data = progress.model_dump()
                    if isinstance(progress_data.get("timestamp"), datetime):
                        progress_data["timestamp"] = progress_data["timestamp"].isoformat()
                elif isinstance(progress, dict):
                    progress_data = progress

            event = {
                "type": "progress",
                "status": status,
                "progress": progress_data,
                "error": current_job.get("error"),
                "cancel_requested": current_job.get("cancel_requested", False),
            }

            if status == JobStatus.AWAITING_REVIEW.value:
                event["type"] = "awaiting_review"
                event["candidate_clips"] = current_job.get("candidate_clips", [])
                yield f"data: {json.dumps(event, default=str)}\n\n"
                break

            # One terminal event includes final results. A terminal progress
            # event first can cause clients to close the stream before clips.
            if status in terminal_states:
                event["type"] = status
                event["clips"] = [
                    c.model_dump(mode="json") if isinstance(c, ClipDetail) else c
                    for c in current_job.get("clips", [])
                ]
                yield f"data: {json.dumps(event, default=str)}\n\n"
                break

            # Only send if something changed
            event_json = json.dumps(event, default=str)
            if event_json != last_progress:
                yield f"data: {event_json}\n\n"
                last_progress = event_json

            await asyncio.sleep(1.0)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
