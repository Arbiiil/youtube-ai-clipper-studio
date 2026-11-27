"""
web.api.routes.settings — Settings management endpoints.
"""

from __future__ import annotations

import os
import asyncio
from functools import lru_cache
import shutil
import subprocess

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from ..models import SettingsRequest, SettingsResponse, SystemHealthResponse
from .. import store as job_store
from .. import config_adapter, worker, youtube_cookies
from ..readiness import get_readiness

router = APIRouter(tags=["settings"])


@lru_cache(maxsize=1)
def _check_gpu() -> bool:
    """Check if CUDA GPU is available."""
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False


def _check_ffmpeg() -> bool:
    """Check if ffmpeg is available."""
    try:
        result = subprocess.run(
            ["ffmpeg", "-version"],
            capture_output=True,
            timeout=5,
        )
        return result.returncode == 0
    except Exception:
        return False


@router.get("/api/settings")
async def get_settings() -> SettingsResponse:
    """Get current settings (API keys are masked)."""
    env = worker.get_settings_env()

    # Check which keys are set (from worker env or os.environ)
    google_key = env.get("GOOGLE_API_KEY", os.environ.get("GOOGLE_API_KEY", ""))
    pexels_key = env.get("PEXELS_API_KEY", os.environ.get("PEXELS_API_KEY", ""))
    hf_token = env.get("HF_TOKEN", os.environ.get("HF_TOKEN", ""))
    nvidia_key = env.get("NVIDIA_API_KEY", os.environ.get("NVIDIA_API_KEY", ""))
    from clipping.providers.config import DEFAULT_LOCAL_MAX_TOKENS, DEFAULT_VLLM_MODEL

    vllm_key = env.get("VLLM_API_KEY", os.environ.get("VLLM_API_KEY", ""))
    vllm_model = env.get("VLLM_MODEL", os.environ.get("VLLM_MODEL", DEFAULT_VLLM_MODEL))
    try:
        local_max_tokens = int(env.get("VLLM_MAX_TOKENS", os.environ.get("VLLM_MAX_TOKENS", DEFAULT_LOCAL_MAX_TOKENS)))
        if not 1 <= local_max_tokens <= 131072:
            local_max_tokens = DEFAULT_LOCAL_MAX_TOKENS
    except (TypeError, ValueError):
        # The provider reports invalid operator settings when selected; listing
        # settings must still work for existing cloud-only installations.
        local_max_tokens = DEFAULT_LOCAL_MAX_TOKENS

    gpu_available = await asyncio.to_thread(_check_gpu)
    default_chain_str = env.get(
        "DEFAULT_GEMINI_FALLBACK_MODELS",
        os.environ.get("DEFAULT_GEMINI_FALLBACK_MODELS", "gemini-3.8-flash,gemini-3.6-flash"),
    )
    default_fallback_models = [m.strip() for m in default_chain_str.split(",") if m.strip()]

    return SettingsResponse(
        **youtube_cookies.status(config_adapter.PROJECT_ROOT),
        google_api_key_set=bool(google_key),
        pexels_api_key_set=bool(pexels_key),
        hf_token_set=bool(hf_token),
        nvidia_api_key_set=bool(nvidia_key),
        vllm_api_key_set=bool(vllm_key),
        vllm_model=vllm_model,
        local_max_tokens=local_max_tokens,
        default_clips=int(env.get("DEFAULT_CLIPS", "7")),
        default_ratio=env.get("DEFAULT_RATIO", "9:16"),
        default_font_style=env.get("DEFAULT_FONT_STYLE", "HORMOZI"),
        default_whisper_model=env.get("DEFAULT_WHISPER_MODEL", "large-v3" if gpu_available else "small"),
        default_whisper_device=env.get("DEFAULT_WHISPER_DEVICE", "cuda" if gpu_available else "cpu"),
        default_ai_provider=env.get("DEFAULT_AI_PROVIDER", "gemini"),
        default_gemini_model=env.get("DEFAULT_GEMINI_MODEL", os.environ.get("DEFAULT_GEMINI_MODEL", "gemini-4-hydrogen")),
        default_gemini_auto_fallback=env.get("DEFAULT_GEMINI_AUTO_FALLBACK", "true").lower() != "false",
        default_gemini_fallback_models=default_fallback_models,
        gpu_available=gpu_available,
    )


@router.post("/api/settings/test-gemini")
async def test_gemini_models(body: dict | None = None) -> dict:
    """Probe the configured Gemini model chain to check live availability."""
    env = worker.get_settings_env()
    payload = body or {}
    api_key = (
        (payload.get("google_api_key") or "").strip()
        or env.get("GOOGLE_API_KEY")
        or os.environ.get("GOOGLE_API_KEY", "")
    )
    if not api_key:
        raise HTTPException(status_code=400, detail="Google Gemini API Key belum diisi.")

    models = payload.get("models")
    if not models:
        primary = env.get("DEFAULT_GEMINI_MODEL", "gemini-4-hydrogen")
        fb_str = env.get("DEFAULT_GEMINI_FALLBACK_MODELS", "gemini-3.8-flash,gemini-3.6-flash")
        models = [primary, *[m.strip() for m in fb_str.split(",") if m.strip()]]
    # Deduplicate preserving order and bound count
    unique_models: list[str] = []
    for m in models:
        name = str(m or "").strip()
        if name and name not in unique_models:
            unique_models.append(name)
    unique_models = unique_models[:6]

    def _probe_all() -> list[dict]:
        import google.genai as genai
        from google.genai import types
        from clipping.engine import _extract_status_code

        client = genai.Client(
            api_key=api_key,
            vertexai=False,
            http_options=types.HttpOptions(
                api_version="v1beta",
                timeout=15000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        results = []
        for model_name in unique_models:
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents="Jawab satu kata: OK",
                )
                txt = (getattr(resp, "text", None) or "").strip()
                results.append({
                    "model": model_name,
                    "ok": bool(txt),
                    "status": "ready" if txt else "empty",
                    "code": 200,
                    "message": "Siap digunakan" if txt else "Respon kosong",
                })
            except Exception as exc:
                code = _extract_status_code(exc)
                msg = str(exc)
                if code == 503 or "high demand" in msg.lower():
                    status_label = "busy"
                    friendly = "Sedang sibuk (503) — akan otomatis dilewati ke fallback"
                elif code == 429 or "quota" in msg.lower():
                    status_label = "quota_exceeded"
                    friendly = "Kuota habis / butuh billing (429) — akan dilewati ke fallback"
                elif code in (401, 403):
                    status_label = "auth_error"
                    friendly = "API key tidak valid atau tidak diizinkan"
                else:
                    status_label = "error"
                    friendly = msg[:160]
                results.append({
                    "model": model_name,
                    "ok": False,
                    "status": status_label,
                    "code": code,
                    "message": friendly,
                })
        return results

    results = await asyncio.to_thread(_probe_all)
    active = next((r["model"] for r in results if r["ok"]), None)
    return {"results": results, "active_model": active}


@router.put("/api/settings/youtube-cookies")
async def upload_youtube_cookies(request: Request) -> dict[str, bool]:
    """Receive a raw Netscape .txt file with a size limit while reading."""
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/octet-stream":
        raise HTTPException(415, "Send the cookies.txt file as application/octet-stream.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > youtube_cookies.MAX_BYTES:
            raise HTTPException(413, "The YouTube cookies file exceeds 1 MiB.")
        data.extend(chunk)
    try:
        youtube_cookies.replace(bytes(data))
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    return youtube_cookies.status(config_adapter.PROJECT_ROOT)


@router.post("/api/settings/youtube-cookies")
async def upload_youtube_cookies_json(body: dict) -> dict[str, bool]:
    """Accept Netscape cookies.txt text inside a JSON payload for browser/proxy compatibility."""
    content = body.get("content")
    if not isinstance(content, str) or not content.strip():
        raise HTTPException(422, "Isi cookies.txt tidak boleh kosong.")
    raw = content.encode("utf-8")
    if len(raw) > youtube_cookies.MAX_BYTES:
        raise HTTPException(413, "File cookies YouTube melebihi 1 MiB.")
    try:
        youtube_cookies.replace(raw)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    return youtube_cookies.status(config_adapter.PROJECT_ROOT)


@router.delete("/api/settings/youtube-cookies")
async def remove_youtube_cookies() -> dict[str, bool]:
    """Clear the session upload and reveal whether an operator file is available."""
    youtube_cookies.clear()
    return youtube_cookies.status(config_adapter.PROJECT_ROOT)


@router.put("/api/settings")
async def update_settings(req: SettingsRequest) -> SettingsResponse:
    """Update settings (API keys and defaults)."""
    env_updates: dict[str, str] = {}

    if req.google_api_key is not None:
        env_updates["GOOGLE_API_KEY"] = req.google_api_key
    if req.pexels_api_key is not None:
        env_updates["PEXELS_API_KEY"] = req.pexels_api_key
    if req.hf_token is not None:
        env_updates["HF_TOKEN"] = req.hf_token
    if req.nvidia_api_key is not None:
        env_updates["NVIDIA_API_KEY"] = req.nvidia_api_key
    if req.default_clips is not None:
        env_updates["DEFAULT_CLIPS"] = str(req.default_clips)
    if req.default_ratio is not None:
        env_updates["DEFAULT_RATIO"] = req.default_ratio.value if hasattr(req.default_ratio, "value") else req.default_ratio
    if req.default_font_style is not None:
        env_updates["DEFAULT_FONT_STYLE"] = req.default_font_style.value if hasattr(req.default_font_style, "value") else req.default_font_style
    if req.default_whisper_model is not None:
        env_updates["DEFAULT_WHISPER_MODEL"] = req.default_whisper_model
    if req.default_whisper_device is not None:
        env_updates["DEFAULT_WHISPER_DEVICE"] = req.default_whisper_device.value if hasattr(req.default_whisper_device, "value") else req.default_whisper_device
    if req.default_ai_provider is not None:
        env_updates["DEFAULT_AI_PROVIDER"] = req.default_ai_provider.value if hasattr(req.default_ai_provider, "value") else req.default_ai_provider
    if req.default_gemini_model is not None:
        env_updates["DEFAULT_GEMINI_MODEL"] = req.default_gemini_model.strip()
    if req.default_gemini_auto_fallback is not None:
        env_updates["DEFAULT_GEMINI_AUTO_FALLBACK"] = "true" if req.default_gemini_auto_fallback else "false"
    if req.default_gemini_fallback_models is not None:
        cleaned = [m.strip() for m in req.default_gemini_fallback_models if m.strip()]
        env_updates["DEFAULT_GEMINI_FALLBACK_MODELS"] = ",".join(cleaned)

    worker.set_settings_env(env_updates)

    return await get_settings()


@router.get("/api/health")
async def health_check() -> SystemHealthResponse:
    """API liveness and system information; use /api/ready for pipeline readiness."""
    gpu_available, ffmpeg_available = await asyncio.gather(
        asyncio.to_thread(_check_gpu), asyncio.to_thread(_check_ffmpeg),
    )
    return SystemHealthResponse(
        status="ok",
        version="1.12.0",
        gpu_available=gpu_available,
        ffmpeg_available=ffmpeg_available,
        jobs_running=job_store.get_running_count(),
        jobs_queued=job_store.get_queued_count(),
    )


@router.get("/api/ready")
async def readiness_check() -> JSONResponse:
    """Fail before starting paid AI work when native renderer imports are broken."""
    result = await asyncio.to_thread(get_readiness)
    return JSONResponse(result, status_code=200 if result["ready"] else 503)
