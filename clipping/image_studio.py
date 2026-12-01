"""
clipping.image_studio — Gambar AI (Product Mockup, Ad Visual & Thumbnail Generator)

Provides free, membership-free AI image & product visual generation inspired by
Mager AI's Gambar AI studio:
  - Prompt-to-image with ready-to-use UMKM / Creator templates
  - Reference image attachments referenced via ``@gambar1``, ``@gambar2``, ...
  - Free AI prompt enhancement (no credit/moods lock)
  - Aspect ratio, quality, and batch count selection (1–4)
  - Persistent local gallery history under ``outputs/images/``
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import tempfile
import textwrap
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

IMAGE_TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "product_coffee",
        "category": "Bisnis & UMKM",
        "name": "Foto Produk Kopi & Kafe",
        "prompt": "Foto produk kopi susu kekinian di atas meja kayu estetik, cahaya pagi hangat dari jendela, depth of field sinematik, kualitas iklan studio",
        "ratio": "1:1",
    },
    {
        "id": "umkm_mockup",
        "category": "Bisnis & UMKM",
        "name": "Mockup Produk UMKM",
        "prompt": "Mockup studio profesional untuk @gambar1 di atas podium marmer minimalis, pencahayaan softbox bersih, bayangan lembut, siap iklan e-commerce",
        "ratio": "4:5",
    },
    {
        "id": "youtube_thumbnail",
        "category": "Kreator & Viral",
        "name": "Thumbnail YouTube Viral",
        "prompt": "Thumbnail YouTube kontras tinggi bergaya kreator modern, subjek ekspresif di kanan dengan rim light biru-oranye, ruang kosong bersih di kiri untuk judul besar",
        "ratio": "16:9",
    },
    {
        "id": "retro_poster",
        "category": "Ide Kreatif",
        "name": "Poster Cetak Saring 70-an",
        "prompt": "Poster konser jazz bergaya cetak saring tahun 70-an, warna hangat terakota dan krem, tekstur kertas vintage, tipografi bold",
        "ratio": "3:4",
    },
    {
        "id": "food_ad",
        "category": "Bisnis & UMKM",
        "name": "Iklan Kuliner Menggugah",
        "prompt": "Foto kuliner close-up super tajam dengan uap hangat dan bahan segar di sekitar piring, lighting editorial restoran bintang lima",
        "ratio": "9:16",
    },
    {
        "id": "lifestyle_cat",
        "category": "Life Style",
        "name": "Ilustrasi Kafe Hujan",
        "prompt": "Kucing oranye tidur nyenyak di dekat jendela kafe saat hujan rintik-rintik, cahaya lampu neon hangat memantul di kaca, gaya sinematik cozy",
        "ratio": "1:1",
    },
]

RATIO_DIMENSIONS: dict[str, tuple[int, int]] = {
    "auto": (1024, 1024),
    "1:1": (1024, 1024),
    "9:16": (768, 1344),
    "16:9": (1344, 768),
    "4:5": (896, 1120),
    "3:4": (896, 1152),
}

_lock = threading.Lock()


def get_images_root() -> Path:
    custom = os.environ.get("OSC_IMAGES_DIR")
    if custom:
        root = Path(custom).resolve()
    else:
        root = (Path(__file__).resolve().parents[1] / "outputs" / "images").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _history_path() -> Path:
    return get_images_root() / "history.json"


def _load_history() -> list[dict[str, Any]]:
    path = _history_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_history(items: list[dict[str, Any]]) -> None:
    path = _history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=str(path.parent),
            prefix=".img-hist-", suffix=".tmp", delete=False,
        ) as f:
            tmp_path = f.name
            json.dump(items, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def list_history() -> list[dict[str, Any]]:
    with _lock:
        return list(_load_history())


def delete_history_item(item_id: str) -> bool:
    with _lock:
        items = _load_history()
        kept = []
        removed = None
        for it in items:
            if it.get("id") == item_id:
                removed = it
            else:
                kept.append(it)
        if removed is None:
            return False
        _save_history(kept)

    root = get_images_root()
    for fname in removed.get("filenames", []):
        candidate = (root / fname).resolve()
        if candidate.parent == root and candidate.is_file():
            try:
                candidate.unlink()
            except OSError:
                pass
    return True


def resolve_reference_tags(prompt: str, ref_filenames: list[str]) -> tuple[str, list[Path]]:
    """
    Resolve ``@gambar1``, ``@gambar2``, ... tokens in *prompt* against uploaded
    reference image basenames stored inside ``outputs/images/refs/``.
    """
    refs_dir = (get_images_root() / "refs").resolve()
    resolved_paths: list[Path] = []
    safe_refs: list[Path] = []
    for name in ref_filenames or []:
        if not name or name in {".", ".."} or any(ch in name for ch in '/\\:\x00'):
            continue
        p = (refs_dir / name).resolve()
        if p.parent == refs_dir and p.is_file():
            safe_refs.append(p)

    def _repl(match: re.Match) -> str:
        idx = int(match.group(1)) - 1
        if 0 <= idx < len(safe_refs):
            path = safe_refs[idx]
            if path not in resolved_paths:
                resolved_paths.append(path)
            return f"[reference image #{idx + 1}]"
        return match.group(0)

    resolved_prompt = re.sub(r"@gambar(\d+)", _repl, prompt or "", flags=re.IGNORECASE)
    # Include explicitly attached refs even if user didn't type @gambarN
    for p in safe_refs:
        if p not in resolved_paths:
            resolved_paths.append(p)
    return resolved_prompt.strip(), resolved_paths


def enhance_prompt(prompt: str, *, api_key: str = "", ratio: str = "auto", quality: str = "standard") -> str:
    """Enhance a user's raw image idea into a richly detailed studio prompt."""
    clean = " ".join(str(prompt or "").split()).strip()
    if not clean:
        return ""

    effective_key = api_key or os.environ.get("GOOGLE_API_KEY", "")
    if effective_key:
        try:
            from google import genai

            client = genai.Client(api_key=effective_key, http_options={"api_version": "v1beta"})
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=(
                    "Rewrite this image generation prompt into a single vivid, high-detail commercial "
                    "photography/design prompt (keep the original subject and language intent, add lighting, "
                    "composition, texture, and lens details; return ONLY the improved prompt text):\n\n"
                    f"Prompt: {clean}\nAspect ratio: {ratio}\nQuality: {quality}"
                ),
            )
            enhanced = " ".join(str(getattr(resp, "text", "") or "").split()).strip()
            if enhanced:
                return enhanced
        except Exception:
            pass

    # Deterministic local prompt enhancer fallback
    quality_note = "ultra-sharp 8k editorial photography, volumetric studio lighting, crisp textures" if quality == "hd" else "clean commercial studio photography, balanced natural lighting, sharp focus"
    return f"{clean}, {quality_note}, professional composition, high aesthetic appeal"


def _render_local_mockup_card(
    prompt: str,
    width: int,
    height: int,
    *,
    ref_paths: list[Path] | None = None,
    variant_index: int = 0,
) -> Image.Image:
    """
    Create a clean local studio visual/mockup composition using PIL when cloud
    image generation is unavailable or ``provider='local'`` is requested.
    """
    palettes = [
        ((17, 24, 39), (79, 70, 229), (244, 114, 182)),
        ((15, 23, 42), (14, 165, 233), (52, 211, 153)),
        ((24, 24, 27), (234, 88, 12), (250, 204, 21)),
        ((20, 16, 36), (139, 92, 246), (56, 189, 248)),
    ]
    c_bg, c_acc1, c_acc2 = palettes[variant_index % len(palettes)]

    img = Image.new("RGB", (width, height), c_bg)
    draw = ImageDraw.Draw(img, "RGBA")

    # Soft studio gradient blobs
    draw.ellipse((-width // 4, -height // 6, int(width * 0.75), int(height * 0.7)), fill=(*c_acc1, 115))
    draw.ellipse((int(width * 0.25), int(height * 0.35), int(width * 1.2), int(height * 1.15)), fill=(*c_acc2, 95))
    img = img.filter(ImageFilter.GaussianBlur(radius=max(24, min(width, height) // 18)))
    draw = ImageDraw.Draw(img, "RGBA")

    # Composite first reference photo cleanly in center studio frame if provided
    if ref_paths:
        try:
            ref = Image.open(ref_paths[0]).convert("RGBA")
            max_w = int(width * 0.68)
            max_h = int(height * 0.52)
            ref.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
            rx = (width - ref.width) // 2
            ry = int(height * 0.14)
            # Soft shadow card behind product
            draw.rounded_rectangle(
                (rx - 20, ry - 20, rx + ref.width + 20, ry + ref.height + 20),
                radius=28,
                fill=(255, 255, 255, 34),
                outline=(255, 255, 255, 90),
                width=2,
            )
            img.paste(ref, (rx, ry), ref)
        except Exception:
            pass

    # Subtle glass card with prompt caption
    card_margin = int(width * 0.08)
    card_y0 = int(height * 0.72)
    card_y1 = int(height * 0.92)
    draw.rounded_rectangle(
        (card_margin, card_y0, width - card_margin, card_y1),
        radius=22,
        fill=(15, 23, 42, 185),
        outline=(255, 255, 255, 70),
        width=2,
    )

    try:
        project_root = Path(__file__).resolve().parents[1]
        font_path = project_root / "custom_fonts" / "Montserrat-Regular.ttf"
        font = ImageFont.truetype(str(font_path), max(18, int(min(width, height) * 0.032))) if font_path.is_file() else ImageFont.load_default()
    except OSError:
        font = ImageFont.load_default()

    wrapped = textwrap.wrap(prompt, width=max(24, int((width - 2 * card_margin) / 18)))[:3]
    ty = card_y0 + 22
    for line in wrapped:
        draw.text((card_margin + 24, ty), line, font=font, fill=(248, 250, 252, 255))
        ty += max(24, int(min(width, height) * 0.042))

    return img


def _generate_via_gemini(
    prompt: str,
    *,
    api_key: str,
    ratio: str,
    count: int,
    ref_paths: list[Path],
) -> list[bytes]:
    """Generate images via Google GenAI (Imagen 3 or Gemini multimodal image model)."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    images_bytes: list[bytes] = []

    if ref_paths:
        # Multimodal generation with attached reference images (@gambar1, @gambar2...)
        parts: list[Any] = [prompt]
        for rp in ref_paths[:4]:
            parts.append(Image.open(rp))
        for _ in range(count):
            resp = client.models.generate_content(
                model="gemini-2.5-flash-image-preview",
                contents=parts,
                config=types.GenerateContentConfig(response_modalities=["IMAGE", "TEXT"]),
            )
            for cand in getattr(resp, "candidates", []) or []:
                for part in getattr(cand.content, "parts", []) or []:
                    inline = getattr(part, "inline_data", None)
                    if inline and getattr(inline, "data", None):
                        raw = inline.data
                        if isinstance(raw, str):
                            raw = base64.b64decode(raw)
                        images_bytes.append(bytes(raw))
                        break
    else:
        aspect = ratio if ratio in {"1:1", "9:16", "16:9", "3:4", "4:3"} else "1:1"
        resp = client.models.generate_images(
            model="imagen-3.0-generate-002",
            prompt=prompt,
            config=types.GenerateImagesConfig(
                number_of_images=count,
                aspect_ratio=aspect,
            ),
        )
        for gen in getattr(resp, "generated_images", []) or []:
            img_obj = getattr(gen, "image", None)
            raw = getattr(img_obj, "image_bytes", None)
            if raw:
                images_bytes.append(bytes(raw))

    return images_bytes


def generate_images(
    prompt: str,
    *,
    ratio: str = "auto",
    quality: str = "standard",
    count: int = 1,
    enhance: bool = False,
    reference_files: list[str] | None = None,
    api_key: str = "",
    provider: str = "auto",
) -> dict[str, Any]:
    """
    Generate 1..4 images and persist them into ``outputs/images/``.

    When ``provider="auto"`` and ``GOOGLE_API_KEY`` is configured, tries Gemini/Imagen
    first and falls back to local studio mockup composition if the cloud model is
    unavailable. Pass ``provider="local"`` for deterministic offline rendering.
    """
    clean_prompt = " ".join(str(prompt or "").split()).strip()
    if not clean_prompt:
        raise ValueError("Prompt gambar tidak boleh kosong.")

    safe_ratio = ratio if ratio in RATIO_DIMENSIONS else "auto"
    safe_quality = "hd" if str(quality).lower() == "hd" else "standard"
    safe_count = max(1, min(int(count or 1), 4))

    resolved_prompt, ref_paths = resolve_reference_tags(clean_prompt, reference_files or [])
    final_prompt = enhance_prompt(resolved_prompt, api_key=api_key, ratio=safe_ratio, quality=safe_quality) if enhance else resolved_prompt

    effective_key = api_key or os.environ.get("GOOGLE_API_KEY", "")
    used_engine = "local-studio"
    cloud_error = None
    raw_images: list[bytes] = []

    if provider != "local" and effective_key:
        try:
            raw_images = _generate_via_gemini(
                final_prompt,
                api_key=effective_key,
                ratio=safe_ratio,
                count=safe_count,
                ref_paths=ref_paths,
            )
            if raw_images:
                used_engine = "gemini-image"
        except Exception as exc:
            cloud_error = str(exc)[:220]

    width, height = RATIO_DIMENSIONS[safe_ratio]
    if safe_quality == "hd":
        width = int(round(width * 1.25))
        height = int(round(height * 1.25))

    root = get_images_root()
    item_id = uuid.uuid4().hex[:12]
    filenames: list[str] = []

    if raw_images:
        for idx, data in enumerate(raw_images[:safe_count]):
            fname = f"img_{item_id}_{idx + 1}.png"
            img = Image.open(io.BytesIO(data)).convert("RGB")
            img.save(root / fname, format="PNG")
            filenames.append(fname)
    else:
        for idx in range(safe_count):
            fname = f"img_{item_id}_{idx + 1}.png"
            img = _render_local_mockup_card(
                final_prompt, width, height, ref_paths=ref_paths, variant_index=idx
            )
            img.save(root / fname, format="PNG")
            filenames.append(fname)

    record = {
        "id": item_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "prompt": clean_prompt,
        "final_prompt": final_prompt,
        "enhanced": bool(enhance),
        "ratio": safe_ratio,
        "quality": safe_quality,
        "count": len(filenames),
        "engine": used_engine,
        "fallback_note": cloud_error if used_engine == "local-studio" and cloud_error else None,
        "reference_files": [p.name for p in ref_paths],
        "filenames": filenames,
        "urls": [f"/api/images/file/{fn}" for fn in filenames],
    }

    with _lock:
        hist = _load_history()
        hist.insert(0, record)
        if len(hist) > 200:
            hist = hist[:200]
        _save_history(hist)

    return record
