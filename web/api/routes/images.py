"""
web.api.routes.images — Gambar AI (Product Visual & AI Image Studio) endpoints.

Completely free of membership/moods/credits restrictions.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from typing import Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from clipping import image_studio
from .. import worker

router = APIRouter(prefix="/api/images", tags=["images"])

ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
MAX_REF_SIZE = 20 * 1024 * 1024  # 20 MB


class ImageGenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=2000)
    ratio: str = Field("auto", pattern=r"^(auto|1:1|9:16|16:9|4:5|3:4)$")
    quality: str = Field("standard", pattern=r"^(standard|hd)$")
    count: int = Field(1, ge=1, le=4)
    enhance: bool = False
    reference_files: list[str] = Field(default_factory=list)
    provider: str = Field("auto", pattern=r"^(auto|local)$")


@router.get("/templates")
async def list_image_templates() -> dict:
    return {
        "templates": image_studio.IMAGE_TEMPLATES,
        "ratios": list(image_studio.RATIO_DIMENSIONS.keys()),
    }


@router.get("")
async def list_generated_images() -> dict:
    items = image_studio.list_history()
    return {"items": items, "total": len(items)}


@router.post("/upload-ref", status_code=201)
async def upload_reference_image(file: UploadFile = File(...)) -> dict:
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Format gambar tidak didukung: {ext}. Gunakan PNG, JPG, atau WEBP.",
        )

    refs_dir = image_studio.get_images_root() / "refs"
    refs_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"ref_{uuid.uuid4().hex[:12]}{ext}"
    dest = (refs_dir / safe_name).resolve()
    if dest.parent != refs_dir.resolve():
        raise HTTPException(status_code=400, detail="Invalid reference image path")

    data = await file.read(MAX_REF_SIZE + 1)
    if not data:
        raise HTTPException(status_code=400, detail="File gambar kosong")
    if len(data) > MAX_REF_SIZE:
        raise HTTPException(status_code=413, detail="Ukuran gambar referensi maksimal 20MB")

    dest.write_bytes(data)
    return {
        "filename": safe_name,
        "size_kb": round(len(data) / 1024, 1),
        "url": f"/api/images/ref/{safe_name}",
    }


@router.post("/generate", status_code=201)
async def generate_image_endpoint(req: ImageGenerateRequest) -> dict:
    env = worker.get_settings_env()
    api_key = env.get("GOOGLE_API_KEY") or os.environ.get("GOOGLE_API_KEY", "")
    try:
        result = await asyncio.to_thread(
            image_studio.generate_images,
            req.prompt,
            ratio=req.ratio,
            quality=req.quality,
            count=req.count,
            enhance=req.enhance,
            reference_files=req.reference_files,
            api_key=api_key,
            provider=req.provider,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@router.get("/file/{filename}")
async def serve_generated_image(filename: str):
    if not filename or filename in {".", ".."} or any(ch in filename for ch in '/\\:\x00'):
        raise HTTPException(status_code=400, detail="Invalid image filename")
    root = image_studio.get_images_root()
    candidate = (root / filename).resolve()
    if candidate.parent != root or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(candidate, media_type="image/png", filename=filename)


@router.get("/ref/{filename}")
async def serve_reference_image(filename: str):
    if not filename or filename in {".", ".."} or any(ch in filename for ch in '/\\:\x00'):
        raise HTTPException(status_code=400, detail="Invalid reference filename")
    refs_dir = (image_studio.get_images_root() / "refs").resolve()
    candidate = (refs_dir / filename).resolve()
    if candidate.parent != refs_dir or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Reference image not found")
    ext = candidate.suffix.lower()
    mtype = "image/jpeg" if ext in {".jpg", ".jpeg"} else "image/webp" if ext == ".webp" else "image/png"
    return FileResponse(candidate, media_type=mtype, filename=filename)


@router.delete("/{image_id}")
async def delete_generated_image(image_id: str) -> dict:
    if not image_studio.delete_history_item(image_id):
        raise HTTPException(status_code=404, detail="Image record not found")
    return {"message": "Gambar dihapus", "id": image_id}
