"""
web.api.config_adapter — Bridge between API JSON payload and the CLI config.

Converts a ``JobCreateRequest`` (or raw dict) into the same
``SimpleNamespace`` object that ``clipping.config.build_config()`` produces,
so the existing pipeline code works unchanged.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
from types import SimpleNamespace

from .youtube_cookies import operator_file

# Import defaults from existing config module
from clipping.config import (
    ASS_ALIGN_169,
    ASS_ALIGN_916,
    ASS_FONT_169,
    ASS_FONT_916,
    ASS_MARGIN_169,
    ASS_MARGIN_916,
    BGM_BASE_VOLUME,
    BGM_MODE,
    BGM_MOODS,
    BGM_DIR,
    DAFTAR_FONT,
    GEMINI_FALLBACK_CHAIN,
    GEMINI_FALLBACK_MODEL,
    GEMINI_MODEL,
    MEDIAPIPE_MODEL_FILENAME,
    NAMA_FONT_THUMBNAIL,
    RENDER_OUTPUT_HEIGHT,
    SCALE_KATA_KHUSUS_169,
    SCALE_KATA_KHUSUS_916,
    URL_FONT_THUMBNAIL,
    URL_GLITCH_VIDEO,
    URL_MEDIAPIPE_MODEL,
    VIDEO_PRESET,
    VIDEO_QUALITY_CQ,
    VIDEO_QUALITY_CRF,
    VIDEO_SCALE_ALGO,
    WARNA_KATA_KHUSUS,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def resolve_upload_path(filename: str) -> str:
    """Resolve an uploaded basename without permitting paths or symlink escapes."""
    if not filename or filename in {".", ".."} or any(ch in filename for ch in '/\\:\x00'):
        raise ValueError("Invalid upload filename")
    upload_dir = (PROJECT_ROOT / "uploads").resolve()
    candidate = (upload_dir / filename).resolve()
    if candidate.parent != upload_dir:
        raise ValueError("Upload path is outside the upload directory")
    return str(candidate)


def build_config_from_payload(
    payload: dict,
    job_id: str,
    *,
    env_overrides: dict | None = None,
) -> SimpleNamespace:
    """
    Convert an API request payload into a ``SimpleNamespace`` config
    compatible with the existing clipping pipeline.

    Parameters
    ----------
    payload : dict
        The job creation payload (from ``JobCreateRequest.model_dump()``).
    job_id : str
        Unique job identifier — used for per-job output directory.
    env_overrides : dict, optional
        Runtime overrides for API keys (e.g. from stored settings).

    Returns
    -------
    SimpleNamespace
        Fully populated config ready for ``run_pipeline(cfg)``.
    """
    env = env_overrides or {}

    # Resolve absolute path to the project root (2 levels up from web/api)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", job_id):
        raise ValueError("Invalid job ID")
    base_dir = str(PROJECT_ROOT)
    outputs_dir = os.path.abspath(os.path.join(base_dir, "outputs", job_id))
    if Path(outputs_dir).resolve().parent != (PROJECT_ROOT / "outputs").resolve():
        raise ValueError("Job output path is outside the outputs directory")
    os.makedirs(outputs_dir, exist_ok=True)
    font_dir = os.path.abspath(os.path.join(base_dir, "custom_fonts"))
    os.makedirs(font_dir, exist_ok=True)

    # Resolve source platform
    source_platform = payload.get("source", "youtube")

    # Resolve face detector model
    face_detector = payload.get("face_detector", "mediapipe")
    yolo_size = payload.get("yolo_size", "8m")

    # Resolve AI provider
    ai_provider = payload.get("ai_provider", "gemini")
    vllm_values = {}
    cache_only = payload.get("load_gemini_json", False) and not payload.get("voiceover", False)
    if ai_provider == "vllm" and not cache_only:
        from clipping.providers.config import vllm_config_values

        # Endpoint and key are operator-controlled, never supplied by a job.
        operator_env = dict(os.environ)
        operator_env.update(env)
        vllm_values = vllm_config_values(
            {name: payload[name] for name in ("vllm_model", "local_max_tokens")
             if payload.get(name) is not None},
            environ=operator_env,
        )

    # Resolve render height
    render_height = payload.get("render_height", str(RENDER_OUTPUT_HEIGHT))

    # Resolve source height
    source_height = payload.get("source_height", "max")
    if source_height != "max":
        try:
            source_height = int(source_height)
        except (ValueError, TypeError):
            source_height = "max"

    # Determine video input path
    upload_filename = payload.get("upload_filename")
    if upload_filename:
        file_video_asli = resolve_upload_path(upload_filename)
    else:
        file_video_asli = os.path.abspath(
            os.path.join(outputs_dir, "video_asli.mp4")
        )

    cookie_path = operator_file(PROJECT_ROOT)
    cfg = SimpleNamespace(
        **vllm_values,
        # Paths
        base_dir=base_dir,
        outputs_dir=outputs_dir,
        font_dir=font_dir,
        file_video_asli=file_video_asli,
        file_font_thumbnail=os.path.abspath(
            os.path.join(base_dir, NAMA_FONT_THUMBNAIL)
        ),
        file_mediapipe_model=os.path.abspath(
            os.path.join(base_dir, MEDIAPIPE_MODEL_FILENAME)
        ),
        # YOLO configs
        face_detector=face_detector,
        yolo_size=yolo_size,
        url_yolo_model=f"https://huggingface.co/Bingsu/adetailer/resolve/main/face_yolov{yolo_size}.pt",
        file_yolo_model=os.path.abspath(
            os.path.join(base_dir, f"face_yolov{yolo_size}.pt")
        ),
        # API keys — prefer env_overrides, then os.environ
        api_key_gemini=env.get("GOOGLE_API_KEY", os.environ.get("GOOGLE_API_KEY", "")),
        hf_token=env.get("HF_TOKEN", os.environ.get("HF_TOKEN", "")),
        pexels_api_key=env.get("PEXELS_API_KEY", os.environ.get("PEXELS_API_KEY", "")),
        # Pengaturan utama
        source_platform=source_platform,
        yt_cookies=str(cookie_path) if cookie_path else None,
        url_youtube=payload.get("url"),
        jumlah_clip=payload.get("clips", 7),
        pilihan_rasio=payload.get("ratio", "9:16"),
        download_source_height=source_height,
        render_output_height=render_height,
        # Konten & Hook
        max_kata_per_subtitle=payload.get("words_per_sub", 5),
        durasi_hook=payload.get("hook_duration", 3),
        hook_source=None,
        hook_source_start=0.0,
        # Hook V2 & Segment Trimming
        hook_v2=payload.get("hook_v2", False),
        hook_v2_items=payload.get("hook_v2_items", 3),
        hook_v2_style=payload.get("hook_v2_style", "controversial_fast_glitch"),
        white_flash_duration=payload.get("white_flash_duration", 0.12),
        no_segment_trim=payload.get("no_segment_trim", False),
        silence_trim=payload.get("silence_trim", False),
        use_broll=payload.get("use_broll", True),
        use_hook_glitch=payload.get("use_hook_glitch", True),
        use_auto_bgm=payload.get("use_auto_bgm", True),
        use_karaoke_effect=payload.get("use_karaoke_effect", True),
        use_split_screen=payload.get("use_split_screen", False),
        use_dynamic_split=payload.get("use_dynamic_split", False),
        split_trigger=payload.get("split_trigger", "diarization"),
        use_camera_switch=payload.get("use_camera_switch", False),
        diarization_num_speakers=payload.get("diarization_speakers", "auto"),
        switch_hold_duration=payload.get("switch_hold_duration", 2.0),
        switch_blend_duration=payload.get("switch_blend_duration", 0.0),
        split_zoom=payload.get("split_zoom", 1.0),
        split_v_align=payload.get("split_v_align", 0.5),
        split_auto_zoom=payload.get("split_auto_zoom", False),
        split_max_zoom=payload.get("split_max_zoom", 2.5),
        # Subtitle & Tipografi
        no_subs=payload.get("no_subs", False),
        gaya_font_aktif=payload.get("font_style", "HORMOZI"),
        daftar_font=DAFTAR_FONT,
        use_advanced_text=payload.get("advanced_text", False),
        use_advanced_text_on_hook=payload.get("advanced_text_hook", False),
        # ASS position values
        ass_align_916=ASS_ALIGN_916,
        ass_margin_916=ASS_MARGIN_916,
        ass_font_916=ASS_FONT_916,
        scale_kata_khusus_916=SCALE_KATA_KHUSUS_916,
        ass_align_169=ASS_ALIGN_169,
        ass_margin_169=ASS_MARGIN_169,
        ass_font_169=ASS_FONT_169,
        scale_kata_khusus_169=SCALE_KATA_KHUSUS_169,
        warna_kata_khusus=WARNA_KATA_KHUSUS,
        # Asset URLs
        url_font_thumbnail=URL_FONT_THUMBNAIL,
        url_glitch_video=URL_GLITCH_VIDEO,
        url_mediapipe_model=URL_MEDIAPIPE_MODEL,
        # BGM
        bgm_base_volume=BGM_BASE_VOLUME,
        bgm_mode=BGM_MODE,
        bgm_moods=BGM_MOODS,
        bgm_dir=BGM_DIR,
        # Whisper
        use_dlp_subs=payload.get("use_dlp_subs", False),
        whisper_model=payload.get("whisper_model", "small"),
        whisper_device=_resolve_whisper_device(payload.get("whisper_device", "auto")),
        whisper_compute_type=_resolve_whisper_compute_type(
            payload.get("whisper_device", "auto"),
            payload.get("whisper_compute_type", "auto"),
        ),
        # AI
        ai_provider=ai_provider,
        api_key_nvidia=env.get("NVIDIA_API_KEY", os.environ.get("NVIDIA_API_KEY", "")),
        nvidia_model=payload.get("nvidia_model", "deepseek-ai/deepseek-v4-pro"),
        gemini_model=payload.get("gemini_model") or env.get("DEFAULT_GEMINI_MODEL", GEMINI_MODEL),
        gemini_fallback_model=payload.get("gemini_fallback_model", GEMINI_FALLBACK_MODEL),
        gemini_fallback_models=_resolve_gemini_fallback_models(payload, env),
        load_gemini_json=payload.get("load_gemini_json", False),
        # Tracking Tuning (use defaults for web GUI)
        track_step=None,
        track_deadzone=None,
        track_smooth=None,
        track_jitter=None,
        track_snap=None,
        track_conf=0.55,
        track_smooth_window=12,
        scene_cut_threshold=18,
        track_iou_threshold=0.2,
        video_quality_cq=payload.get("video_cq", VIDEO_QUALITY_CQ),
        video_quality_crf=payload.get("video_crf", VIDEO_QUALITY_CRF),
        video_bitrate=payload.get("video_bitrate", "auto"),
        video_sharpen=payload.get("video_sharpen", False),
        video_preset=payload.get("video_preset", VIDEO_PRESET),
        video_scale_algo=payload.get("video_scale_algo", VIDEO_SCALE_ALGO),
        box_face_detection=False,
        dev_mode=False,
        dev_mode_with_output=False,
        dev_mode_with_output_merge=False,
        track_lines=False,
        static_crop=payload.get("static_crop", False),
        # Voice-Over Commentary
        voiceover=payload.get("voiceover", False),
        voiceover_lang=payload.get("voiceover_lang", "id"),
        voiceover_style=payload.get("voiceover_style", "analysis"),
        voiceover_length=payload.get("voiceover_length", "short"),
        voiceover_voice=(
            payload.get("voiceover_voice")
            or ("id-ID-ArdiNeural" if payload.get("voiceover_lang", "id") == "id" else "en-US-AvaNeural")
        ),
        voiceover_volume=payload.get("voiceover_volume", 1.0),
        original_volume=payload.get("original_volume", 0.15),
        edge_glow=payload.get("edge_glow", False),
        edge_glow_mode=payload.get("edge_glow_mode", "smooth"),
        # Watermark
        watermark_enabled=bool(payload.get("watermark_enabled", False) and payload.get("watermark_text")),
        watermark_text=payload.get("watermark_text"),
        watermark_image=None,
        watermark_opacity=payload.get("watermark_opacity", 70),
        watermark_position=payload.get("watermark_position", "top-right"),
        watermark_padding=24,
        watermark_font_size=32,
        watermark_scale=0.15,
        # Story Clip Mode (not supported via web yet)
        story_mode=False,
        story_recipe_path=None,
        sources_json_path=None,
        story_output_dir=None,
        skip_download=False,
        # Creative Modes, Review Before Render, Hook Templates & Motion Tracking
        job_mode=payload.get("job_mode", "clipper"),
        tracking_mode=payload.get("tracking_mode", "face"),
        compile_reel=bool(payload.get("compile_reel", False)),
        review_before_render=bool(payload.get("review_before_render", False)),
        hook_template=payload.get("hook_template", "none"),
        hook_template_text=payload.get("hook_template_text", ""),
        hook_template_subtitle=payload.get("hook_template_subtitle", ""),
        hook_audio_sfx=payload.get("hook_audio_sfx", "none"),
        scoreboard_team_a=payload.get("scoreboard_team_a", "HOME"),
        scoreboard_team_b=payload.get("scoreboard_team_b", "AWAY"),
        scoreboard_score_a=payload.get("scoreboard_score_a", "0"),
        scoreboard_score_b=payload.get("scoreboard_score_b", "0"),
        scoreboard_clock=payload.get("scoreboard_clock", "LIVE"),
        recap_lang=payload.get("recap_lang", "id"),
        recap_voice=payload.get("recap_voice"),
        recap_duration=int(payload.get("recap_duration", 60) or 60),
    )

    return cfg


def _has_cuda_gpu() -> bool:
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:
        return False


def _resolve_whisper_device(device: str) -> str:
    if device == "auto":
        return "cuda" if _has_cuda_gpu() else "cpu"
    return device


def _resolve_whisper_compute_type(device: str, compute_type: str) -> str:
    resolved_device = _resolve_whisper_device(device)
    if not compute_type or compute_type == "auto":
        return "float16" if resolved_device == "cuda" else "int8"
    if resolved_device == "cpu" and compute_type == "float16":
        return "int8"
    return compute_type


def _resolve_gemini_fallback_models(payload: dict, env: dict) -> list[str]:
    auto_fallback = payload.get("gemini_auto_fallback")
    if auto_fallback is None:
        auto_fallback = env.get("DEFAULT_GEMINI_AUTO_FALLBACK", "true").lower() != "false"
    if not auto_fallback:
        return []
    raw = payload.get("gemini_fallback_models")
    if raw is None:
        env_chain = env.get("DEFAULT_GEMINI_FALLBACK_MODELS")
        if env_chain:
            raw = [m.strip() for m in env_chain.split(",") if m.strip()]
        else:
            raw = list(GEMINI_FALLBACK_CHAIN[1:])
    if isinstance(raw, str):
        return [m.strip() for m in raw.split(",") if m.strip()]
    return [str(m).strip() for m in raw if str(m).strip()]
