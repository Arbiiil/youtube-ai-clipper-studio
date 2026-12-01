"""
web.api.worker — Background task runner for the clipping pipeline.

Wraps ``clipping.runner.run_pipeline()`` in an asyncio task with
progress reporting via the job store.
"""

from __future__ import annotations

import asyncio
import glob
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from scripts.studio_logging import job_context, log_event

from .config_adapter import build_config_from_payload
from .models import ClipDetail, JobStatus
from . import store
from . import youtube_cookies

# The shared renderer uses process-wide FFmpeg scratch names and settings.
# Keep API jobs serial until the renderer itself supports concurrent execution.
MAX_CONCURRENT_JOBS = 1
if os.environ.get("MAX_CONCURRENT_JOBS", "1") != "1":
    logging.getLogger(__name__).warning(
        "API jobs run one at a time because the renderer shares temporary files."
    )
_semaphore = asyncio.Semaphore(MAX_CONCURRENT_JOBS)
_executor = ThreadPoolExecutor(max_workers=MAX_CONCURRENT_JOBS)
_tasks: dict[str, asyncio.Task] = {}
_running_jobs: set[str] = set()

# Store settings overrides (API keys etc.) in memory + persist locally across restarts
_SETTINGS_PATH = Path(__file__).resolve().parents[2] / "outputs" / ".runtime_settings.json"
_settings_env: dict[str, str] = {}


def _settings_persistence_enabled() -> bool:
    return (
        os.environ.get("PYTHON_DOTENV_DISABLED") != "1"
        and "PYTEST_CURRENT_TEST" not in os.environ
    )


def _load_persisted_settings() -> None:
    if not _settings_persistence_enabled() or not _SETTINGS_PATH.is_file():
        return
    try:
        data = json.loads(_SETTINGS_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            _settings_env.update({str(k): str(v) for k, v in data.items() if isinstance(v, str)})
    except Exception:
        pass


_load_persisted_settings()


def set_settings_env(env: dict[str, str]) -> None:
    """Update runtime settings environment."""
    global _settings_env
    _settings_env.update(env)
    if _settings_persistence_enabled():
        try:
            _SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            _SETTINGS_PATH.write_text(json.dumps(_settings_env, indent=2), encoding="utf-8")
            os.chmod(_SETTINGS_PATH, 0o600)
        except Exception:
            pass


def get_settings_env() -> dict[str, str]:
    """Get current settings environment."""
    return dict(_settings_env)


class JobCancelled(Exception):
    """Internal signal raised at safe pipeline boundaries."""


class _JobTrace:
    """Record pipeline boundaries without logging source content or settings."""

    def __init__(self, job_id: str):
        self.job_id = job_id
        self.started = time.monotonic()
        self.stage = None
        self.stage_started = self.started
        self.active = False

    def begin(self, stage: str) -> None:
        self.finish()
        self.stage = stage
        self.stage_started = time.monotonic()
        self.active = True
        log_event("stage_started", component="worker", job_id=self.job_id, stage=stage)

    def finish(self, status: str = "completed", error: Exception | None = None) -> None:
        if self.active:
            log_event(
                "stage_" + status, component="worker", job_id=self.job_id, stage=self.stage,
                elapsed_ms=round((time.monotonic() - self.stage_started) * 1000, 2),
                level="ERROR" if status == "failed" else "WARNING" if status == "fallback" else "INFO",
                error=error,
            )
            self.active = False

    def terminal(self, status: str, error: Exception | None = None, count: int | None = None) -> None:
        log_event(
            "job_" + status, component="worker", job_id=self.job_id, stage=self.stage,
            level="ERROR" if status == "failed" else "INFO", error=error, count=count,
            elapsed_ms=round((time.monotonic() - self.started) * 1000, 2),
        )


def _check_cancelled(job_id: str) -> None:
    if store.is_cancel_requested(job_id):
        raise JobCancelled()


def _validate_analysis_config(cfg) -> None:
    """Validate only the provider that will actually be called."""
    from clipping.providers.validation import validate_analysis_config

    validate_analysis_config(cfg, probe=False)


def is_job_active(job_id: str) -> bool:
    """Include the small interval between terminal state and thread completion."""
    task = _tasks.get(job_id)
    return job_id in _running_jobs or (task is not None and not task.done())


def cancel_job(job_id: str) -> bool:
    """Cancel a queued task, or request cancellation of a running thread."""
    if not store.request_cancel(job_id):
        return False
    log_event("job_cancel_requested", component="worker", job_id=job_id, stage="queue" if job_id not in _running_jobs else "running")
    if job_id not in _running_jobs:
        task = _tasks.get(job_id)
        if task is not None:
            task.cancel()
        store.finish_job(job_id)
        log_event("job_cancelled", component="worker", job_id=job_id, stage="queue")
    return True


async def cancel_all_jobs() -> None:
    """Request shutdown without pretending active native operations stopped."""
    for job_id in list(_tasks):
        cancel_job(job_id)
    # Let cancelled queued tasks release their semaphore waiters/callbacks.
    await asyncio.sleep(0)


def _clips_from_manifest(job_id: str, manifest: list[dict]) -> list[ClipDetail]:
    """Expose only successful, existing renderer outputs to the Studio."""
    clips = []
    for entry in manifest:
        if entry.get("status") != "success" or not entry.get("video_exists", False):
            continue
        try:
            filename = os.path.basename(entry.get("output_file") or entry.get("video_path") or "")
            if not filename:
                continue
            thm_path = entry.get("thumbnail_path") or ""
            thm_name = os.path.basename(thm_path) if thm_path and os.path.isfile(thm_path) else None
            clips.append(ClipDetail(
                rank=entry.get("rank", 0), viral_score=entry.get("viral_score"),
                title=entry.get("title_indonesia", ""), title_en=entry.get("title_inggris", ""),
                filename=filename, duration=entry.get("duration"),
                start_time=entry.get("start_time"), end_time=entry.get("end_time"),
                download_url=f"/api/outputs/{quote(job_id, safe='')}/{quote(filename, safe='')}",
                thumbnail_url=(f"/api/outputs/{quote(job_id, safe='')}/{quote(thm_name, safe='')}" if thm_name else None),
                metadata=entry,
            ))
        except (ValueError, TypeError) as exc:
            # This helper also runs on the error path. Invalid metadata must
            # never prevent the worker from publishing its final failed state.
            logging.getLogger(__name__).warning("Invalid renderer metadata (%s)", type(exc).__name__)
            log_event("clip_metadata_invalid", component="worker", level="WARNING", job_id=job_id, stage="finalize", error=exc)
    return clips


def _run_pipeline_sync(job_id: str, payload: dict) -> None:
    """
    Run the clipping pipeline synchronously (called from thread pool).

    This function updates the job store at each pipeline step so the
    frontend can poll or receive SSE progress updates.
    """
    render_manifest: list[dict] = []
    trace = _JobTrace(job_id)
    token = job_context.set(job_id)
    log_event("job_started", component="worker", job_id=job_id)
    try:
        trace.begin("configure")
        _check_cancelled(job_id)
        # Build config from API payload
        cfg = build_config_from_payload(
            payload, job_id, env_overrides=_settings_env
        )

        _validate_analysis_config(cfg)

        # --- Step 1: Download ---
        trace.begin("download")
        store.set_status(job_id, JobStatus.DOWNLOADING)
        store.update_progress(
            job_id,
            step="download",
            step_number=1,
            total_steps=7,
            message="Mengunduh video...",
            percent=5.0,
        )

        from clipping import engine

        source_platform = getattr(cfg, "source_platform", "youtube")

        # If upload file, skip download
        if payload.get("upload_filename"):
            log_event("download_skipped", component="worker", job_id=job_id, stage="download", status="uploaded_source")
            upload_path = cfg.file_video_asli
            if not os.path.exists(upload_path):
                raise ValueError("File upload tidak ditemukan.")
            cfg.file_video_asli = upload_path
            store.update_progress(
                job_id,
                step="download",
                step_number=1,
                total_steps=7,
                message="Menggunakan file upload.",
                percent=14.0,
            )
        else:
            if not cfg.url_youtube:
                if os.path.exists(cfg.file_video_asli):
                    log_event("download_skipped", component="worker", job_id=job_id, stage="download", status="cached_source")
                    store.update_progress(
                        job_id,
                        step="download",
                        step_number=1,
                        total_steps=7,
                        message="Bypass download: menggunakan video lama.",
                        percent=14.0,
                    )
                else:
                    raise ValueError("Video asli tidak ditemukan di Job ID tersebut. File mungkin sudah terhapus.")
            else:
                set_cb = getattr(engine, "set_download_progress_callback", None)
                last_report = [0.0]

                def _on_download_progress(d: dict) -> None:
                    _check_cancelled(job_id)
                    if d.get("status") != "downloading":
                        return
                    now_t = time.monotonic()
                    if now_t - last_report[0] < 2.0:
                        return
                    last_report[0] = now_t
                    total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                    dl = d.get("downloaded_bytes") or 0
                    speed = d.get("speed") or 0
                    eta = d.get("eta")
                    frag_idx = d.get("fragment_index")
                    frag_cnt = d.get("fragment_count")
                    spd_txt = f"{speed / 1048576:.1f} MB/s" if speed else "-- MB/s"
                    eta_txt = f"ETA {eta}s" if eta is not None else ""
                    if total > 0:
                        frac = min(1.0, dl / total)
                        pct_ui = 5.0 + (9.0 * frac)
                        msg = f"Mengunduh video: {frac * 100:.0f}% ({dl / 1048576:.0f}/{total / 1048576:.0f} MB · {spd_txt}{' · ' + eta_txt if eta_txt else ''})"
                    elif frag_cnt:
                        frac = min(1.0, (frag_idx or 0) / frag_cnt)
                        pct_ui = 5.0 + (9.0 * frac)
                        msg = f"Mengunduh fragmen {frag_idx}/{frag_cnt} ({dl / 1048576:.0f} MB · {spd_txt})"
                    else:
                        pct_ui = 7.0
                        msg = f"Mengunduh video: {dl / 1048576:.1f} MB ({spd_txt})"
                    store.update_progress(
                        job_id,
                        step="download",
                        step_number=1,
                        total_steps=7,
                        message=msg,
                        percent=pct_ui,
                    )

                if set_cb is not None:
                    set_cb(_on_download_progress)
                try:
                    engine.download_video(
                        cfg.url_youtube,
                        cfg.file_video_asli,
                        getattr(cfg, "use_dlp_subs", False),
                        getattr(cfg, "download_source_height", "max"),
                        source_platform=source_platform,
                        yt_cookies=youtube_cookies.for_download(
                            source_platform, cfg.url_youtube, getattr(cfg, "yt_cookies", None)
                        ),
                    )
                finally:
                    if set_cb is not None:
                        set_cb(None)
                store.update_progress(
                    job_id,
                    step="download",
                    step_number=1,
                    total_steps=7,
                    message="Video berhasil diunduh.",
                    percent=14.0,
                )

        _check_cancelled(job_id)
        # --- Step 2: Transcribe ---
        trace.begin("transcribe")
        store.set_status(job_id, JobStatus.TRANSCRIBING)
        store.update_progress(
            job_id,
            step="transcribe",
            step_number=2,
            total_steps=7,
            message="Memulai transkripsi...",
            percent=15.0,
        )

        transkrip_lengkap = ""
        data_segmen = []

        # Try YouTube JSON3 subs first
        json3_files = glob.glob(str(Path(cfg.file_video_asli).with_suffix("")) + ".*.json3")
        file_json3 = json3_files[0] if json3_files else None

        if source_platform == "youtube" and getattr(cfg, "use_dlp_subs", False) and file_json3 and os.path.exists(file_json3):
            transkrip_lengkap, data_segmen = engine.parse_youtube_json3_subs(
                file_json3, max_words_per_subtitle=cfg.max_kata_per_subtitle
            )

        if not transkrip_lengkap or not data_segmen:
            transkrip_lengkap, data_segmen = engine.transcribe_video(
                cfg.file_video_asli,
                max_words_per_subtitle=cfg.max_kata_per_subtitle,
                model_size=cfg.whisper_model,
                device=cfg.whisper_device,
                compute_type=cfg.whisper_compute_type,
            )

        # Persist transcript segments for Pre-Render Review resume & Quick Hook Editor
        seg_cache_path = os.path.join(cfg.outputs_dir, "transcript_segments.json")
        try:
            with open(seg_cache_path, "w", encoding="utf-8") as f:
                json.dump(data_segmen, f, ensure_ascii=False)
        except OSError:
            pass

        store.update_progress(
            job_id,
            step="transcribe",
            step_number=2,
            total_steps=7,
            message="Transkripsi selesai.",
            percent=35.0,
        )

        _check_cancelled(job_id)
        job_mode = str(getattr(cfg, "job_mode", "clipper") or "clipper").lower()

        # --- Special Mode: Story Recap ("Video panjang jadi satu cerita") ---
        if job_mode == "story_recap":
            trace.begin("analyze")
            store.set_status(job_id, JobStatus.ANALYZING)
            store.update_progress(
                job_id,
                step="analyze",
                step_number=3,
                total_steps=7,
                message="Menyusun naskah & alur Story Recap dengan AI...",
                percent=42.0,
            )
            import cv2
            from clipping import story_recap as story_recap_mod, studio

            cap_sr = cv2.VideoCapture(cfg.file_video_asli)
            sr_fps = cap_sr.get(cv2.CAP_PROP_FPS) or 30.0
            sr_frames = cap_sr.get(cv2.CAP_PROP_FRAME_COUNT) or 0
            sr_h = int(cap_sr.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1080
            cap_sr.release()
            sr_dur = (sr_frames / sr_fps) if sr_fps > 0 and sr_frames > 0 else 0.0

            plan = story_recap_mod.generate_story_recap_plan(transkrip_lengkap, cfg, video_duration=sr_dur)
            with open(os.path.join(cfg.outputs_dir, "story_recap_plan.json"), "w", encoding="utf-8") as f:
                json.dump(plan, f, indent=2, ensure_ascii=False)

            _check_cancelled(job_id)
            trace.begin("render")
            store.set_status(job_id, JobStatus.RENDERING)
            store.update_progress(
                job_id,
                step="render",
                step_number=6,
                total_steps=7,
                message="Merender Story Recap (narator AI + adegan + subtitle)...",
                percent=68.0,
            )
            _, target_h_sr = studio._get_render_dims(cfg, cfg.pilihan_rasio, source_h=sr_h)
            video_encoder = studio.detect_video_encoder(cfg, target_h=target_h_sr)
            recap_item = story_recap_mod.render_story_recap(plan, cfg, video_encoder)
            render_manifest = [recap_item]
            manifest_path = os.path.join(cfg.outputs_dir, "render_manifest.json")
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(render_manifest, f, ensure_ascii=False, indent=2)
            clips = _clips_from_manifest(job_id, render_manifest)
            store.finish_job(job_id, clips=clips, error=None if clips else "Story Recap gagal dirender.")
            trace.finish()
            trace.terminal("completed" if clips else "failed", count=len(clips))
            return

        # --- Step 3: AI Analysis ---
        trace.begin("analyze")
        store.set_status(job_id, JobStatus.ANALYZING)
        store.update_progress(
            job_id,
            step="analyze",
            step_number=3,
            total_steps=7,
            message="Menganalisis dengan AI... Provider dapat melakukan retry otomatis; tahap ini bisa memerlukan beberapa menit.",
            percent=36.0,
        )

        gemini_output_path = os.path.join(cfg.outputs_dir, "gemini_response.json")
        from clipping.providers.metadata import save_run_metadata

        if getattr(cfg, "load_gemini_json", False) and os.path.exists(gemini_output_path):
            log_event("analysis_reused", component="worker", job_id=job_id, stage="analyze")
            with open(gemini_output_path, "r", encoding="utf-8") as f:
                hasil_json = json.load(f)
            save_run_metadata(cfg, cached=True)
        elif job_mode == "highlight_reel" and len((transkrip_lengkap or "").strip()) < 40:
            from clipping import highlight_reel as hr_mod
            hasil_json = hr_mod.build_action_fallback_clips(
                cfg.file_video_asli, num_clips=cfg.jumlah_clip, cfg=cfg
            )
            with open(gemini_output_path, "w", encoding="utf-8") as f:
                json.dump(hasil_json, f, indent=4, ensure_ascii=False)
        else:
            try:
                hasil_json = engine.analyze_with_ai(transkrip_lengkap, cfg)
            except Exception:
                if getattr(cfg, "ai_run_meta", None):
                    try:
                        save_run_metadata(cfg)
                    except (OSError, TypeError, ValueError) as metadata_error:
                        # A sidecar write failure must not hide the AI failure.
                        log_event(
                            "analysis_metadata_failed", component="worker", level="WARNING",
                            job_id=job_id, stage="analyze", error=metadata_error,
                        )
                raise
            with open(gemini_output_path, "w", encoding="utf-8") as f:
                json.dump(hasil_json, f, indent=4, ensure_ascii=False)
            save_run_metadata(cfg)

        ai_meta = getattr(cfg, "ai_run_meta", None)
        if ai_meta:
            store.update_job(job_id, ai_meta=ai_meta)
            used_model = ai_meta.get("model")
            if used_model:
                fallback_note = " (fallback otomatis)" if ai_meta.get("fallback_used") else ""
                analyze_msg = f"AI menemukan {len(hasil_json)} klip viral via {used_model}{fallback_note}."
            else:
                analyze_msg = f"AI menemukan {len(hasil_json)} klip viral."
        else:
            analyze_msg = f"AI menemukan {len(hasil_json)} klip viral."

        store.update_progress(
            job_id,
            step="analyze",
            step_number=3,
            total_steps=7,
            message=analyze_msg,
            percent=50.0,
        )

        _check_cancelled(job_id)
        # --- Step 4: Metadata ---
        trace.begin("metadata")
        from clipping import metadata

        hasil_json = metadata.normalize_and_validate(hasil_json)
        if not hasil_json:
            raise ValueError("AI tidak menghasilkan klip yang valid untuk dirender.")
        metadata_path = os.path.join(cfg.outputs_dir, "metadata_preview.json")
        metadata.save_metadata_preview(hasil_json, path=metadata_path)

        store.update_progress(
            job_id,
            step="metadata",
            step_number=4,
            total_steps=7,
            message="Metadata dinormalisasi.",
            percent=55.0,
        )

        # --- Optional Step 4.2: Pause for Pre-Render Review ("Cek dulu sebelum dirender") ---
        if getattr(cfg, "review_before_render", False):
            candidates_path = os.path.join(cfg.outputs_dir, "candidate_clips.json")
            with open(candidates_path, "w", encoding="utf-8") as f:
                json.dump(hasil_json, f, indent=2, ensure_ascii=False)
            store.set_candidates(
                job_id,
                hasil_json,
                message=f"Review dulu aktif: {len(hasil_json)} kandidat klip siap dipilih sebelum dirender.",
            )
            trace.finish()
            log_event("job_awaiting_review", component="worker", job_id=job_id, stage="review", count=len(hasil_json))
            return

        # --- Step 4.5: AI Voice-Over Commentary (optional, edge-tts) ---
        if getattr(cfg, "voiceover", False):
            _check_cancelled(job_id)
            trace.begin("voiceover")
            from clipping import voiceover as voiceover_mod

            store.update_progress(
                job_id,
                step="metadata",
                step_number=4,
                total_steps=7,
                message=f"Membuat AI Voice-Over ({cfg.voiceover_lang}, {cfg.voiceover_style}) untuk {len(hasil_json)} klip...",
                percent=55.5,
            )
            for klip in hasil_json:
                _check_cancelled(job_id)
                try:
                    start = float(klip["start_time"])
                    end = float(klip["end_time"])
                    snippet_lines = []
                    for seg in data_segmen:
                        if float(seg["end"]) > start and float(seg["start"]) < end:
                            seg_text = seg.get("text") or " ".join(w["word"] for w in seg.get("words", []))
                            if seg_text:
                                snippet_lines.append(seg_text)
                    snippet_text = " ".join(snippet_lines)
                    script = voiceover_mod.generate_commentary_script(
                        snippet_text,
                        cfg,
                        style=cfg.voiceover_style,
                        language=cfg.voiceover_lang,
                        length=cfg.voiceover_length,
                    )
                    if script:
                        vo_audio_path, vo_segments = voiceover_mod.synthesize_voice(
                            script,
                            cfg.voiceover_voice,
                            cfg.outputs_dir,
                            str(klip["rank"]),
                        )
                        if os.path.exists(vo_audio_path):
                            klip["voiceover"] = {
                                "script": script,
                                "audio_path": vo_audio_path,
                                "segments": vo_segments,
                                "voice": cfg.voiceover_voice,
                            }
                except Exception as exc_vo:
                    print(f"   ⚠️ Gagal generate voice-over untuk Rank {klip.get('rank')}: {exc_vo}")
            trace.finish()

        _check_cancelled(job_id)
        # --- Step 5: Diarization (optional) ---
        trace.begin("renderer_import")
        diarization_data = None
        from clipping import studio, diarization as diarization_mod
        trace.finish()

        if (
            (getattr(cfg, "use_split_screen", False) and cfg.split_trigger == "diarization")
            or getattr(cfg, "use_camera_switch", False)
        ) and studio._is_vertical_ratio(cfg.pilihan_rasio):
            trace.begin("diarization")
            try:
                store.update_progress(
                    job_id,
                    step="diarization",
                    step_number=5,
                    total_steps=7,
                    message="Menjalankan speaker diarization...",
                    percent=56.0,
                )
                audio_path = str(Path(cfg.outputs_dir) / "diarization_audio.wav")
                diarization_mod.extract_audio(cfg.file_video_asli, audio_path)
                num_speakers_arg = getattr(cfg, "diarization_num_speakers", 2)
                min_spk = None
                max_spk = None

                if str(num_speakers_arg).lower() == "auto":
                    max_faces = studio.estimate_speaker_count_from_video(cfg.file_video_asli, cfg)
                    num_speakers_arg = "auto"
                    min_spk = max(1, max_faces)
                    max_spk = min_spk + 2

                diarization_data = diarization_mod.run_diarization(
                    audio_path,
                    hf_token=cfg.hf_token,
                    num_speakers=num_speakers_arg,
                    min_speakers=min_spk,
                    max_speakers=max_spk,
                )
                if os.path.exists(audio_path):
                    os.remove(audio_path)
            except Exception as e:
                trace.finish("fallback", error=e)
                store.update_progress(
                    job_id,
                    step="diarization",
                    step_number=5,
                    total_steps=7,
                    message=f"Diarization gagal: {e}. Fallback ke mode biasa.",
                    percent=58.0,
                )
                diarization_data = None
            else:
                trace.finish()
        else:
            log_event("stage_skipped", component="worker", job_id=job_id, stage="diarization")

        _check_cancelled(job_id)
        # --- Step 6: Render Preparation ---
        trace.begin("render_prepare")
        store.set_status(job_id, JobStatus.RENDERING)
        store.update_progress(
            job_id,
            step="render",
            step_number=6,
            total_steps=7,
            message="Menyiapkan rendering...",
            percent=60.0,
        )

        os.environ["OSC_VIDEO_SCALE_ALGO"] = str(getattr(cfg, "video_scale_algo", "lanczos"))

        import cv2

        cap_e = cv2.VideoCapture(cfg.file_video_asli)
        src_h_e = int(cap_e.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap_e.release()

        target_w_e, target_h_e = studio._get_render_dims(cfg, cfg.pilihan_rasio, source_h=src_h_e)
        video_encoder = studio.detect_video_encoder(cfg, target_h=target_h_e)

        file_glitch_ts = None
        if cfg.use_hook_glitch:
            cap_g = cv2.VideoCapture(cfg.file_video_asli)
            source_h_g = int(cap_g.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cap_g.release()
            file_glitch_ts = studio.siapkan_glitch_video(
                cfg.pilihan_rasio, cfg, video_encoder, source_h=source_h_g
            )

        # --- Step 7: Render Each Clip ---
        from clipping import hook_manager

        total_clips = len(hasil_json)

        custom_hook_path = None
        if getattr(cfg, "hook_source", None):
            custom_hook_path = hook_manager.download_custom_hook(cfg)

        trace.begin("render")
        for idx, klip in enumerate(sorted(hasil_json, key=lambda x: x["rank"])):
            _check_cancelled(job_id)
            clip_num = idx + 1
            clip_started = time.monotonic()
            log_event("clip_started", component="worker", job_id=job_id, stage="render",
                      clip_index=clip_num, clip_rank=klip.get("rank"))
            store.update_progress(
                job_id,
                step="render",
                step_number=6,
                total_steps=7,
                message=f"Merender klip {clip_num}/{total_clips}...",
                percent=60.0 + (35.0 * clip_num / total_clips),
            )

            if custom_hook_path:
                klip["custom_hook_info"] = {"file_path": custom_hook_path}

            hasil_render = studio.proses_klip(
                klip["rank"],
                klip,
                cfg.pilihan_rasio,
                file_glitch_ts,
                data_segmen,
                cfg,
                video_encoder,
                diarization_data=diarization_data,
            )
            if not isinstance(hasil_render, dict):
                hasil_render = {"rank": klip["rank"], "status": "failed", "error": "Renderer returned no result"}
            succeeded = hasil_render.get("status") == "success" and bool(hasil_render.get("video_exists"))
            log_event(
                "clip_completed" if succeeded else "clip_failed", component="worker", job_id=job_id,
                stage="render", clip_index=clip_num, clip_rank=klip.get("rank"), level="INFO" if succeeded else "ERROR",
                elapsed_ms=round((time.monotonic() - clip_started) * 1000, 2),
            )
            render_manifest.append(hasil_render)
            # Keep completed work visible even if cancellation happens next.
            manifest_path = os.path.join(cfg.outputs_dir, "render_manifest.json")
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(render_manifest, f, ensure_ascii=False, indent=2)
            _check_cancelled(job_id)

        # --- Optional Compiled Highlight Reel ---
        if job_mode == "highlight_reel" and getattr(cfg, "compile_reel", False):
            from clipping import highlight_reel as hr_mod
            compiled = hr_mod.compile_highlight_reel(render_manifest, cfg, video_encoder)
            if compiled:
                render_manifest.insert(0, compiled)

        # --- Save manifest ---
        trace.begin("finalize")
        manifest_path = os.path.join(cfg.outputs_dir, "render_manifest.json")
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(render_manifest, f, ensure_ascii=False, indent=2)

        # --- Build clip details for the job store ---
        clips = _clips_from_manifest(job_id, render_manifest)

        failed_count = total_clips - len(clips)
        error = None
        if failed_count:
            error = f"{failed_count}/{total_clips} klip gagal dirender. Lihat render_manifest.json untuk detail."
        store.finish_job(job_id, clips=clips, error=error)
        trace.finish()
        terminal_status = "cancelled" if store.is_cancel_requested(job_id) else "failed" if failed_count else "completed"
        trace.terminal(terminal_status, count=len(clips))

    except JobCancelled:
        trace.finish("cancelled")
        store.finish_job(job_id, clips=_clips_from_manifest(job_id, render_manifest))
        trace.terminal("cancelled")
    except Exception as exc:
        trace.finish("failed", error=exc)
        trace.terminal("failed", error=exc)
        import re as _re
        clean_err = _re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).strip()
        error_msg = f"{type(exc).__name__}: {clean_err}"
        lower_err = clean_err.lower()
        if "403" in lower_err or "not a bot" in lower_err or "sign in to confirm" in lower_err:
            error_msg += (
                "\n\n💡 YouTube memblokir unduhan anonim dari IP server cloud (HTTP 403 / verifikasi bot). "
                "Cara mengatasinya:\n"
                "1) Buka menu Settings → Cookies YouTube, lalu unggah file cookies.txt dari browser Anda, ATAU\n"
                "2) Gunakan mode 'Upload File' di New Job untuk mengunggah file video MP4 secara langsung."
            )
        store.finish_job(job_id, clips=_clips_from_manifest(job_id, render_manifest), error=error_msg)
    finally:
        job_context.reset(token)


async def submit_job(job_id: str, payload: dict) -> None:
    """
    Submit a job to the background worker queue.

    Uses a semaphore to limit concurrency and runs the pipeline
    in a thread pool to avoid blocking the async event loop.
    """
    if is_job_active(job_id):
        raise ValueError("Job is already running")

    log_event("job_queued", component="worker", job_id=job_id, stage="queue")

    async def _run():
        try:
            async with _semaphore:
                _running_jobs.add(job_id)
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(
                    _executor, _run_pipeline_sync, job_id, payload
                )
        except Exception as exc:
            log_event("job_dispatch_failed", component="worker", level="ERROR", job_id=job_id, stage="queue", error=exc)
            raise
        finally:
            _running_jobs.discard(job_id)

    task = asyncio.create_task(_run())
    _tasks[job_id] = task

    def _forget(done_task):
        if _tasks.get(job_id) is done_task:
            _tasks.pop(job_id, None)

    task.add_done_callback(_forget)


def _run_render_selected_sync(job_id: str, payload: dict, selected_clips: list[dict]) -> None:
    """Render user-approved candidate clips after Pre-Render Review."""
    render_manifest: list[dict] = []
    trace = _JobTrace(job_id)
    token = job_context.set(job_id)
    try:
        trace.begin("review_render_prepare")
        _check_cancelled(job_id)
        cfg = build_config_from_payload(payload, job_id, env_overrides=_settings_env)

        seg_cache_path = os.path.join(cfg.outputs_dir, "transcript_segments.json")
        data_segmen: list[dict] = []
        if os.path.isfile(seg_cache_path):
            with open(seg_cache_path, "r", encoding="utf-8") as f:
                data_segmen = json.load(f)

        from clipping import studio, hook_manager

        store.set_status(job_id, JobStatus.RENDERING)
        store.update_progress(
            job_id,
            step="render",
            step_number=6,
            total_steps=7,
            message=f"Menyiapkan rendering {len(selected_clips)} klip terpilih...",
            percent=60.0,
        )

        os.environ["OSC_VIDEO_SCALE_ALGO"] = str(getattr(cfg, "video_scale_algo", "lanczos"))
        import cv2
        cap_e = cv2.VideoCapture(cfg.file_video_asli)
        src_h_e = int(cap_e.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1080
        cap_e.release()
        _, target_h_e = studio._get_render_dims(cfg, cfg.pilihan_rasio, source_h=src_h_e)
        video_encoder = studio.detect_video_encoder(cfg, target_h=target_h_e)

        file_glitch_ts = None
        if cfg.use_hook_glitch:
            file_glitch_ts = studio.siapkan_glitch_video(
                cfg.pilihan_rasio, cfg, video_encoder, source_h=src_h_e
            )

        custom_hook_path = hook_manager.download_custom_hook(cfg) if getattr(cfg, "hook_source", None) else None
        total_clips = len(selected_clips)
        trace.begin("render")

        for idx, klip in enumerate(sorted(selected_clips, key=lambda x: x["rank"])):
            _check_cancelled(job_id)
            clip_num = idx + 1
            store.update_progress(
                job_id,
                step="render",
                step_number=6,
                total_steps=7,
                message=f"Merender klip terpilih {clip_num}/{total_clips}...",
                percent=60.0 + (35.0 * clip_num / max(1, total_clips)),
            )
            if custom_hook_path:
                klip["custom_hook_info"] = {"file_path": custom_hook_path}
            hasil_render = studio.proses_klip(
                klip["rank"],
                klip,
                cfg.pilihan_rasio,
                file_glitch_ts,
                data_segmen,
                cfg,
                video_encoder,
            )
            if not isinstance(hasil_render, dict):
                hasil_render = {"rank": klip["rank"], "status": "failed", "error": "Renderer returned no result"}
            render_manifest.append(hasil_render)
            manifest_path = os.path.join(cfg.outputs_dir, "render_manifest.json")
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(render_manifest, f, ensure_ascii=False, indent=2)
            _check_cancelled(job_id)

        if str(getattr(cfg, "job_mode", "clipper")).lower() == "highlight_reel" and getattr(cfg, "compile_reel", False):
            from clipping import highlight_reel as hr_mod
            compiled = hr_mod.compile_highlight_reel(render_manifest, cfg, video_encoder)
            if compiled:
                render_manifest.insert(0, compiled)

        manifest_path = os.path.join(cfg.outputs_dir, "render_manifest.json")
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(render_manifest, f, ensure_ascii=False, indent=2)

        clips = _clips_from_manifest(job_id, render_manifest)
        failed_count = max(0, total_clips - len(clips))
        error = f"{failed_count}/{total_clips} klip gagal dirender." if failed_count else None
        store.finish_job(job_id, clips=clips, error=error)
        trace.finish()
        trace.terminal("failed" if failed_count else "completed", count=len(clips))
    except JobCancelled:
        trace.finish("cancelled")
        store.finish_job(job_id, clips=_clips_from_manifest(job_id, render_manifest))
        trace.terminal("cancelled")
    except Exception as exc:
        trace.finish("failed", error=exc)
        trace.terminal("failed", error=exc)
        store.finish_job(job_id, clips=_clips_from_manifest(job_id, render_manifest), error=f"{type(exc).__name__}: {exc}")
    finally:
        job_context.reset(token)


async def submit_review_render(job_id: str, payload: dict, selected_clips: list[dict]) -> None:
    """Queue rendering for user-approved candidate clips."""
    if is_job_active(job_id):
        raise ValueError("Job is already running")

    async def _run():
        try:
            async with _semaphore:
                _running_jobs.add(job_id)
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(
                    _executor, _run_render_selected_sync, job_id, payload, selected_clips
                )
        finally:
            _running_jobs.discard(job_id)

    task = asyncio.create_task(_run())
    _tasks[job_id] = task
    task.add_done_callback(lambda t: _tasks.pop(job_id, None) if _tasks.get(job_id) is t else None)


def _run_clip_hook_rerender_sync(job_id: str, payload: dict, rank: int, hook_update: dict) -> None:
    """Re-render a single clip with an updated hook template configuration."""
    token = job_context.set(job_id)
    try:
        cfg = build_config_from_payload(payload, job_id, env_overrides=_settings_env)
        manifest_path = os.path.join(cfg.outputs_dir, "render_manifest.json")
        if not os.path.isfile(manifest_path):
            raise ValueError("render_manifest.json tidak ditemukan untuk job ini.")
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)

        target_idx = next((i for i, e in enumerate(manifest) if int(e.get("rank", -1)) == int(rank)), None)
        if target_idx is None:
            raise ValueError(f"Klip Rank {rank} tidak ditemukan di manifest.")

        clip_entry = dict(manifest[target_idx])
        clip_entry["hook_template_config"] = dict(hook_update)

        seg_cache_path = os.path.join(cfg.outputs_dir, "transcript_segments.json")
        data_segmen: list[dict] = []
        if os.path.isfile(seg_cache_path):
            with open(seg_cache_path, "r", encoding="utf-8") as f:
                data_segmen = json.load(f)

        from clipping import studio
        import cv2

        store.set_status(job_id, JobStatus.RENDERING)
        store.update_progress(
            job_id, step="render", step_number=6, total_steps=7,
            message=f"Memperbarui Hook Template ({hook_update.get('template')}) untuk Klip #{rank}...",
            percent=75.0,
        )
        cap_e = cv2.VideoCapture(cfg.file_video_asli)
        src_h_e = int(cap_e.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1080
        cap_e.release()
        _, target_h_e = studio._get_render_dims(cfg, cfg.pilihan_rasio, source_h=src_h_e)
        video_encoder = studio.detect_video_encoder(cfg, target_h=target_h_e)
        file_glitch_ts = studio.siapkan_glitch_video(cfg.pilihan_rasio, cfg, video_encoder, source_h=src_h_e) if cfg.use_hook_glitch else None

        updated_render = studio.proses_klip(
            rank, clip_entry, cfg.pilihan_rasio, file_glitch_ts, data_segmen, cfg, video_encoder
        )
        if isinstance(updated_render, dict):
            manifest[target_idx] = updated_render
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, ensure_ascii=False, indent=2)

        clips = _clips_from_manifest(job_id, manifest)
        store.finish_job(job_id, clips=clips, error=None)
    except Exception as exc:
        store.finish_job(job_id, error=f"Gagal memperbarui hook klip #{rank}: {exc}")
    finally:
        job_context.reset(token)


async def submit_clip_hook_rerender(job_id: str, payload: dict, rank: int, hook_update: dict) -> None:
    """Queue a single-clip re-render after Quick Hook Editor changes."""
    if is_job_active(job_id):
        raise ValueError("Job is already running")

    async def _run():
        try:
            async with _semaphore:
                _running_jobs.add(job_id)
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(
                    _executor, _run_clip_hook_rerender_sync, job_id, payload, rank, hook_update
                )
        finally:
            _running_jobs.discard(job_id)

    task = asyncio.create_task(_run())
    _tasks[job_id] = task
    task.add_done_callback(lambda t: _tasks.pop(job_id, None) if _tasks.get(job_id) is t else None)
