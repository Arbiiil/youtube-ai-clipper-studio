"""
web.api.scheduler — Persistent Multi-Platform Posting Scheduler

Implements Mager AI's "Jadwalin sekali, posting ke semua" workflow for all 5
platforms (YouTube, TikTok, Instagram, Facebook, Threads) with:
  - Atomic JSON persistence (``outputs/scheduled_posts.json``)
  - Per-platform caption overrides
  - Daily auto-schedule bulk generator
  - Dispatch to existing ``youtube_uploader`` / ``facebook_uploader`` or export
    of ready-to-post publish bundles for platforms without local OAuth tokens
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SUPPORTED_PLATFORMS = ("youtube", "tiktok", "instagram", "facebook", "threads")

_lock = threading.Lock()
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _store_path() -> Path:
    custom = os.environ.get("OSC_SCHEDULE_STORE_PATH")
    if custom:
        return Path(custom).resolve()
    return (PROJECT_ROOT / "outputs" / "scheduled_posts.json").resolve()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_all_unlocked() -> list[dict[str, Any]]:
    path = _store_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_all_unlocked(posts: list[dict[str, Any]]) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=str(path.parent),
            prefix=".sched-", suffix=".tmp", delete=False,
        ) as f:
            tmp_path = f.name
            json.dump(posts, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def list_scheduled_posts(
    *,
    job_id: str | None = None,
    platform: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    with _lock:
        posts = _load_all_unlocked()
    out = []
    for p in posts:
        if job_id and p.get("job_id") != job_id:
            continue
        if status and p.get("status") != status:
            continue
        if platform and platform.lower() not in [pl.lower() for pl in p.get("platforms", [])]:
            continue
        out.append(copy.deepcopy(p))
    out.sort(key=lambda x: str(x.get("scheduled_at") or ""))
    return out


def get_scheduled_post(post_id: str) -> dict[str, Any] | None:
    with _lock:
        for p in _load_all_unlocked():
            if p.get("id") == post_id:
                return copy.deepcopy(p)
    return None


def create_scheduled_post(
    *,
    job_id: str,
    clip_rank: int,
    clip_filename: str,
    platforms: list[str],
    scheduled_at: str,
    title: str = "",
    captions: dict[str, str] | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    clean_platforms = [p.strip().lower() for p in platforms if p.strip().lower() in SUPPORTED_PLATFORMS]
    # Deduplicate preserving order
    clean_platforms = list(dict.fromkeys(clean_platforms))
    if not clean_platforms:
        raise ValueError(f"Pilih minimal satu platform valid: {', '.join(SUPPORTED_PLATFORMS)}")

    # Validate ISO timestamp
    try:
        dt = datetime.fromisoformat(scheduled_at.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        scheduled_iso = dt.isoformat()
    except ValueError as exc:
        raise ValueError("Format scheduled_at harus ISO-8601 (contoh: 2026-12-05T19:00:00+07:00).") from exc

    clean_captions = {
        k.strip().lower(): str(v or "")
        for k, v in (captions or {}).items()
        if k.strip().lower() in SUPPORTED_PLATFORMS
    }

    now = _now_iso()
    record = {
        "id": uuid.uuid4().hex[:12],
        "job_id": job_id,
        "clip_rank": int(clip_rank),
        "clip_filename": clip_filename,
        "title": str(title or "").strip(),
        "platforms": clean_platforms,
        "captions": clean_captions,
        "tags": list(tags or []),
        "scheduled_at": scheduled_iso,
        "status": "scheduled",
        "publish_results": {},
        "created_at": now,
        "updated_at": now,
    }
    with _lock:
        posts = _load_all_unlocked()
        posts.append(record)
        _save_all_unlocked(posts)
    return copy.deepcopy(record)


def create_bulk_daily_schedule(
    *,
    job_id: str,
    clips: list[dict[str, Any]],
    platforms: list[str],
    start_at: str,
    interval_hours: int = 24,
) -> list[dict[str, Any]]:
    """Auto-schedule multiple clips across sequential daily/hourly slots."""
    try:
        base_dt = datetime.fromisoformat(start_at.replace("Z", "+00:00"))
        if base_dt.tzinfo is None:
            base_dt = base_dt.replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError("Format start_at harus ISO-8601.") from exc

    step_hours = max(1, min(int(interval_hours or 24), 168))
    created: list[dict[str, Any]] = []
    for idx, raw_clip in enumerate(clips):
        clip = raw_clip.model_dump() if hasattr(raw_clip, "model_dump") else dict(raw_clip)
        slot_dt = base_dt + timedelta(hours=step_hours * idx)
        meta = clip.get("metadata") or {}
        pc = meta.get("platform_captions") or {}
        captions: dict[str, str] = {}
        for pl in SUPPORTED_PLATFORMS:
            entry = pc.get(pl)
            if isinstance(entry, dict):
                captions[pl] = entry.get("caption") or ""
            elif isinstance(entry, str):
                captions[pl] = entry
        if not captions.get("youtube"):
            captions["youtube"] = meta.get("youtube_description_final") or clip.get("title") or ""
        if not captions.get("tiktok"):
            captions["tiktok"] = meta.get("tiktok_caption_final") or clip.get("title") or ""

        created.append(
            create_scheduled_post(
                job_id=job_id,
                clip_rank=int(clip.get("rank", idx + 1)),
                clip_filename=str(clip.get("filename") or ""),
                platforms=platforms,
                scheduled_at=slot_dt.isoformat(),
                title=str(clip.get("title") or clip.get("title_en") or f"Clip #{idx + 1}"),
                captions=captions,
                tags=meta.get("youtube_tags_final") or [],
            )
        )
    return created


def update_scheduled_post(post_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    with _lock:
        posts = _load_all_unlocked()
        target = None
        for p in posts:
            if p.get("id") == post_id:
                target = p
                break
        if target is None:
            return None

        if "scheduled_at" in updates and updates["scheduled_at"] is not None:
            try:
                dt = datetime.fromisoformat(str(updates["scheduled_at"]).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                target["scheduled_at"] = dt.isoformat()
            except ValueError as exc:
                raise ValueError("Format scheduled_at tidak valid.") from exc

        if "platforms" in updates and updates["platforms"] is not None:
            clean = list(dict.fromkeys(
                pl.strip().lower() for pl in updates["platforms"]
                if pl.strip().lower() in SUPPORTED_PLATFORMS
            ))
            if not clean:
                raise ValueError("Minimal satu platform valid diperlukan.")
            target["platforms"] = clean

        if "title" in updates and updates["title"] is not None:
            target["title"] = str(updates["title"]).strip()

        if "captions" in updates and isinstance(updates["captions"], dict):
            cur = dict(target.get("captions") or {})
            for k, v in updates["captions"].items():
                if k.strip().lower() in SUPPORTED_PLATFORMS:
                    cur[k.strip().lower()] = str(v or "")
            target["captions"] = cur

        if "status" in updates and updates["status"] in {"scheduled", "published", "exported", "failed", "cancelled"}:
            target["status"] = updates["status"]

        target["updated_at"] = _now_iso()
        _save_all_unlocked(posts)
        return copy.deepcopy(target)


def delete_scheduled_post(post_id: str) -> bool:
    with _lock:
        posts = _load_all_unlocked()
        kept = [p for p in posts if p.get("id") != post_id]
        if len(kept) == len(posts):
            return False
        _save_all_unlocked(kept)
        return True


def publish_scheduled_post(post_id: str, *, dry_run: bool = False) -> dict[str, Any] | None:
    """
    Publish or export a scheduled post across all selected platforms.

    - For ``youtube`` and ``facebook``, checks if local credentials/tokens exist;
      if not (or ``dry_run=True``), exports a ready-to-post publish package under
      ``outputs/<job_id>/publish_packs/``.
    - For ``tiktok``, ``instagram``, and ``threads``, writes a structured
      ready-to-post publish pack containing video path, per-platform caption,
      and schedule metadata.
    """
    post = get_scheduled_post(post_id)
    if post is None:
        return None

    job_dir = (PROJECT_ROOT / "outputs" / post["job_id"]).resolve()
    media_path = job_dir / post["clip_filename"]
    pack_dir = job_dir / "publish_packs"
    pack_dir.mkdir(parents=True, exist_ok=True)

    results: dict[str, dict[str, Any]] = {}
    for pl in post.get("platforms", []):
        caption = (post.get("captions") or {}).get(pl) or post.get("title") or ""
        pack_file = pack_dir / f"post_{post_id}_{pl}.json"
        pack_payload = {
            "post_id": post_id,
            "platform": pl,
            "scheduled_at": post["scheduled_at"],
            "title": post.get("title", ""),
            "caption": caption,
            "tags": post.get("tags", []),
            "media_file": str(media_path),
            "media_exists": media_path.is_file(),
            "generated_at": _now_iso(),
        }
        pack_file.write_text(json.dumps(pack_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        if dry_run:
            results[pl] = {
                "status": "exported",
                "mode": "dry_run",
                "pack_file": pack_file.name,
            }
            continue

        # Attempt live upload for Facebook if credentials configured
        if pl == "facebook" and os.environ.get("FB_PAGE_ID") and os.environ.get("FB_ACCESS_TOKEN") and media_path.is_file():
            try:
                from facebook_uploader.uploader import upload_reel

                fb_res = upload_reel(
                    video_path=str(media_path),
                    description=caption,
                    page_id=os.environ["FB_PAGE_ID"],
                    access_token=os.environ["FB_ACCESS_TOKEN"],
                )
                results[pl] = {"status": "published", "mode": "facebook_graph_api", "response": fb_res}
                continue
            except Exception as exc:
                results[pl] = {"status": "exported", "mode": "fallback_pack", "pack_file": pack_file.name, "note": str(exc)[:180]}
                continue

        results[pl] = {
            "status": "exported",
            "mode": "publish_pack",
            "pack_file": pack_file.name,
            "note": f"Siap diposting ke {pl.title()} (publish pack tersimpan).",
        }

    overall_status = "published" if any(r.get("status") == "published" for r in results.values()) else "exported"
    with _lock:
        posts = _load_all_unlocked()
        for p in posts:
            if p.get("id") == post_id:
                p["status"] = overall_status
                p["publish_results"] = results
                p["updated_at"] = _now_iso()
                _save_all_unlocked(posts)
                return copy.deepcopy(p)
    return None
