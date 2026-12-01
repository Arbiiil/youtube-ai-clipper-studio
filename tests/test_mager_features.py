"""Tests for Mager-inspired creator studio features (excluding membership)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from clipping import config as config_mod
from clipping import engine, highlight_reel, image_studio, metadata, story_recap
from clipping.studio import hook_templates, motion_tracking
from web.api import scheduler, store, worker
from web.api.app import app
from web.api.models import ClipDetail, JobStatus
from web.api.routes import files as files_route


def test_hook_templates_render_and_composite_all_styles():
    frame = np.zeros((640, 360, 3), dtype=np.uint8)
    for tpl in ("quote", "typewriter", "breaking_news", "scoreboard"):
        cfg = hook_templates.normalize_hook_template_config({
            "template": tpl,
            "text": "Momen Paling Gila!",
            "subtitle": "@CreatorID",
            "team_a": "INA",
            "team_b": "JPN",
            "score_a": "2",
            "score_b": "1",
            "clock": "89'",
            "audio_sfx": "auto",
        })
        assert cfg["template"] == tpl
        assert cfg["audio_sfx"] != "none"
        out = hook_templates.composite_hook_overlay_bgr(frame, cfg, t=1.2, duration=3.0)
        assert out.shape == frame.shape
        assert int(out.sum()) > 0

    # 'none' leaves frame unchanged
    unchanged = hook_templates.composite_hook_overlay_bgr(frame, {"template": "none"})
    assert np.array_equal(unchanged, frame)


def test_hook_audio_sfx_synthesis(tmp_path):
    wav_path = str(tmp_path / "test_sfx.wav")
    out = hook_templates.synthesize_hook_audio_sfx("news_chime", wav_path, duration=1.0)
    assert out == wav_path
    assert os.path.isfile(wav_path)
    assert os.path.getsize(wav_path) > 1000


def test_action_motion_tracker_follows_moving_ball():
    tracker = motion_tracking.ActionMotionTracker(640, 360)
    f1 = np.zeros((360, 640, 3), dtype=np.uint8)
    cv2.circle(f1, (120, 180), 18, (255, 255, 255), -1)
    tracker.update(f1)

    f2 = np.zeros((360, 640, 3), dtype=np.uint8)
    cv2.circle(f2, (520, 180), 18, (255, 255, 255), -1)
    cx, cy, box = tracker.update(f2)
    assert box is not None
    assert 200 <= cx <= 560
    assert 120 <= cy <= 240


def test_highlight_reel_prompt_only_applied_in_highlight_mode():
    default_cfg = SimpleNamespace(job_mode="clipper", hook_v2=False, no_segment_trim=True)
    sports_cfg = SimpleNamespace(
        job_mode="highlight_reel", hook_v2=False, no_segment_trim=True,
        scoreboard_team_a="ARS", scoreboard_team_b="MCI",
    )
    p_default = engine.get_analysis_prompt("[0.0 - 10.0] hello", 3, 3, cfg=default_cfg)
    p_sports = engine.get_analysis_prompt("[0.0 - 10.0] goal!", 3, 3, cfg=sports_cfg)
    assert "HIGHLIGHT REEL OLAHRAGA" not in p_default
    assert "HIGHLIGHT REEL OLAHRAGA" in p_sports
    assert "ARS vs MCI" in p_sports


def test_story_recap_plan_normalization_and_5_platform_captions():
    raw = {
        "title_indonesia": "Perjalanan Gila Dari Nol Sampai Juara",
        "title_inggris": "Wild Journey From Zero to Champion",
        "hastag": "#storyrecap #motivation #shorts",
        "description_hook": "Nobody believed this comeback was possible.",
        "description_context": "A full 60-second recap of the turning points.",
        "keyword_tags": ["story", "recap", "comeback", "shorts", "viral"],
        "beats": [
            {"narration": "Awalnya semua meragukan tim ini.", "start_time": 5.0, "end_time": 18.0},
            {"narration": "Tapi di menit akhir semuanya berubah!", "start_time": 120.0, "end_time": 140.0},
        ],
    }
    plan = story_recap.normalize_recap_plan(raw, video_duration=150.0)
    assert len(plan["beats"]) == 2
    assert "Awalnya semua" in plan["narration_script"]
    pc = plan["platform_captions"]
    assert set(pc.keys()) == {"youtube", "tiktok", "instagram", "facebook", "threads"}
    assert len(pc["threads"]["caption"]) <= 500


def test_metadata_adds_5_platform_captions_without_breaking_legacy_fields():
    items = metadata.normalize_and_validate([{
        "rank": 1,
        "viral_score": 92,
        "start_time": 10.0,
        "end_time": 45.0,
        "title_indonesia": "Rahasia Fokus Kerja",
        "title_inggris": "The Secret to Deep Focus",
        "hastag": "#focus #productivity",
        "description_hook": "Stop multitasking right now.",
        "description_context": "Why single-tasking doubles output.",
        "keyword_tags": ["focus", "productivity", "work", "habits", "tips"],
        "tiktok_title_id": "Kenapa Multitasking Bikin Lambat",
        "tiktok_caption_id": "Coba trik fokus ini mulai besok.",
        "tiktok_caption": "Try this deep focus trick tomorrow.",
    }])
    assert len(items) == 1
    item = items[0]
    assert item["youtube_title_final"] == "The Secret to Deep Focus"
    assert set(item["platform_captions"].keys()) == {"youtube", "tiktok", "instagram", "facebook", "threads"}
    assert "#focus" in item["platform_captions"]["instagram"]["caption"]
    assert "#focus" in item["platform_captions"]["facebook"]["caption"]


def test_review_before_render_and_quick_hook_editor_api(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "PERSIST_PATH", str(tmp_path / "jobs.json"))
    store._jobs.clear()

    job_id = store.create_job(url="https://youtu.be/dQw4w9WgXcQ", config={"review_before_render": True})
    candidates = [
        {"rank": 1, "viral_score": 94, "title_indonesia": "Klip Satu", "title_inggris": "Clip One", "start_time": 10.0, "end_time": 40.0, "alasan": "Hook kuat"},
        {"rank": 2, "viral_score": 78, "title_indonesia": "Klip Dua", "title_inggris": "Clip Two", "start_time": 50.0, "end_time": 80.0, "alasan": "Cukup menarik"},
    ]
    store.set_candidates(job_id, candidates)

    # Confirm awaiting_review survives store reload
    store._jobs.clear()
    store._load()
    reloaded = store.get_job(job_id)
    assert reloaded["status"] == JobStatus.AWAITING_REVIEW.value
    assert len(reloaded["candidate_clips"]) == 2

    submitted_review = {}
    async def fake_submit_review(jid, payload, selected):
        submitted_review["job_id"] = jid
        submitted_review["selected"] = selected

    monkeypatch.setattr(worker, "submit_review_render", fake_submit_review)
    monkeypatch.setattr(worker, "is_job_active", lambda jid: False)

    client = TestClient(app)
    res_cand = client.get(f"/api/jobs/{job_id}/candidates")
    assert res_cand.status_code == 200
    assert res_cand.json()["total"] == 2

    # Reject zero approved clips
    res_empty = client.post(f"/api/jobs/{job_id}/review", json={
        "clips": [{"rank": 1, "approved": False}, {"rank": 2, "approved": False}]
    })
    assert res_empty.status_code == 400

    # Approve only Rank 1 with Breaking News hook template
    res_ok = client.post(f"/api/jobs/{job_id}/review", json={
        "clips": [
            {"rank": 1, "approved": True, "title_indonesia": "Judul Editan", "hook_template": "breaking_news", "hook_template_text": "BARU TERUNGKAP!", "hook_audio_sfx": "news_chime"},
            {"rank": 2, "approved": False},
        ]
    })
    assert res_ok.status_code == 200
    assert len(submitted_review["selected"]) == 1
    assert submitted_review["selected"][0]["title_indonesia"] == "Judul Editan"
    assert submitted_review["selected"][0]["hook_template_config"]["template"] == "breaking_news"

    # Quick Hook Editor on a completed clip
    store.finish_job(job_id, clips=[ClipDetail(
        rank=1, viral_score=94, title="Judul Editan", filename="highlight_rank_1_ready.mp4",
        download_url=f"/api/outputs/{job_id}/highlight_rank_1_ready.mp4",
    )])
    hook_called = {}
    async def fake_hook_rerender(jid, payload, rank, hook_update):
        hook_called.update(job_id=jid, rank=rank, hook_update=hook_update)

    monkeypatch.setattr(worker, "submit_clip_hook_rerender", fake_hook_rerender)
    res_hook = client.post(f"/api/jobs/{job_id}/clips/1/hook", json={
        "template": "typewriter",
        "text": "Tonton sampai habis!",
        "audio_sfx": "typewriter",
    })
    assert res_hook.status_code == 200
    assert hook_called["rank"] == 1
    assert hook_called["hook_update"]["template"] == "typewriter"


def test_5_platform_scheduler_api_crud_bulk_and_publish(monkeypatch, tmp_path):
    monkeypatch.setenv("OSC_SCHEDULE_STORE_PATH", str(tmp_path / "scheduled_posts.json"))
    monkeypatch.setattr(store, "PERSIST_PATH", str(tmp_path / "jobs.json"))
    monkeypatch.setattr(scheduler, "PROJECT_ROOT", tmp_path)
    store._jobs.clear()

    job_id = store.create_job(url="https://youtu.be/dQw4w9WgXcQ")
    store.finish_job(job_id, clips=[
        ClipDetail(
            rank=1, viral_score=95, title="Klip 1", filename="clip1.mp4",
            download_url=f"/api/outputs/{job_id}/clip1.mp4",
            metadata={"platform_captions": {"youtube": {"caption": "YT cap"}, "threads": {"caption": "Threads cap"}}},
        ),
        ClipDetail(
            rank=2, viral_score=88, title="Klip 2", filename="clip2.mp4",
            download_url=f"/api/outputs/{job_id}/clip2.mp4",
            metadata={"platform_captions": {"tiktok": {"caption": "TT cap"}}},
        ),
    ])

    client = TestClient(app)
    res_bulk = client.post("/api/schedule/bulk", json={
        "job_id": job_id,
        "platforms": ["youtube", "tiktok", "instagram", "facebook", "threads"],
        "start_at": "2026-12-10T12:00:00+07:00",
        "interval_hours": 24,
    })
    assert res_bulk.status_code == 201
    created = res_bulk.json()["posts"]
    assert len(created) == 2
    assert created[0]["captions"]["threads"] == "Threads cap"

    post_id = created[0]["id"]
    res_patch = client.patch(f"/api/schedule/{post_id}", json={"title": "Updated Post"})
    assert res_patch.status_code == 200
    assert res_patch.json()["title"] == "Updated Post"

    res_pub = client.post(f"/api/schedule/{post_id}/publish", json={"dry_run": True})
    assert res_pub.status_code == 200
    assert res_pub.json()["status"] == "exported"
    assert set(res_pub.json()["publish_results"].keys()) == {"youtube", "tiktok", "instagram", "facebook", "threads"}

    res_del = client.delete(f"/api/schedule/{post_id}")
    assert res_del.status_code == 200


def test_gambar_ai_studio_api_with_reference_and_free_enhance(monkeypatch, tmp_path):
    monkeypatch.setenv("OSC_IMAGES_DIR", str(tmp_path / "images"))
    client = TestClient(app)

    res_tpl = client.get("/api/images/templates")
    assert res_tpl.status_code == 200
    assert len(res_tpl.json()["templates"]) >= 4

    # Upload a reference photo
    ref_img_path = tmp_path / "product.png"
    Image.new("RGB", (64, 64), (200, 100, 50)).save(ref_img_path)
    with open(ref_img_path, "rb") as f:
        res_up = client.post("/api/images/upload-ref", files={"file": ("product.png", f, "image/png")})
    assert res_up.status_code == 201
    ref_name = res_up.json()["filename"]

    # Generate image with @gambar1 and free prompt enhance (local deterministic provider)
    res_gen = client.post("/api/images/generate", json={
        "prompt": "Foto produk kopi @gambar1 di atas meja kayu hangat",
        "ratio": "1:1",
        "quality": "standard",
        "count": 2,
        "enhance": True,
        "reference_files": [ref_name],
        "provider": "local",
    })
    assert res_gen.status_code == 201
    body = res_gen.json()
    assert body["count"] == 2
    assert body["enhanced"] is True
    assert "[reference image #1]" in body["final_prompt"]
    assert len(body["urls"]) == 2

    # Serve generated image
    res_file = client.get(body["urls"][0])
    assert res_file.status_code == 200
    assert res_file.headers["content-type"] == "image/png"

    # History & delete
    assert client.get("/api/images").json()["total"] == 1
    assert client.delete(f"/api/images/{body['id']}").status_code == 200
    assert client.get("/api/images").json()["total"] == 0


def test_upload_limit_and_cli_mode_flags():
    assert files_route.MAX_UPLOAD_SIZE >= 5 * 1024 * 1024 * 1024
    cfg = config_mod.build_config([
        "--url", "https://youtu.be/dQw4w9WgXcQ",
        "--job-mode", "highlight_reel",
        "--tracking-mode", "action",
        "--compile-reel",
        "--hook-template", "scoreboard",
        "--scoreboard-team-a", "IND",
        "--scoreboard-team-b", "AUS",
        "--hook-audio-sfx", "whistle",
    ])
    assert cfg.job_mode == "highlight_reel"
    assert cfg.tracking_mode == "action"
    assert cfg.compile_reel is True
    assert cfg.hook_template == "scoreboard"
    assert cfg.scoreboard_team_a == "IND"
    assert cfg.hook_audio_sfx == "whistle"
