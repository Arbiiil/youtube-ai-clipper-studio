"""
clipping.studio.hook_templates — Ready-to-Use Visual Hook Templates & Audio Hook SFX

Provides Mager-style visual hook overlays rendered cleanly on top of video frames
without a complex timeline editor:
  - ``none``          : No template overlay (default, preserves legacy behavior)
  - ``quote``         : Editorial quote card with accent quotation marks & speaker label
  - ``typewriter``    : Animated character-by-character typewriter reveal + cursor
  - ``breaking_news`` : Red/white BREAKING NEWS live badge, lower-third headline & ticker
  - ``scoreboard``    : Sports broadcast scoreboard (Team A vs Team B, Score A - Score B, clock)

Also synthesizes lightweight audio hook SFX via FFmpeg lavfi (no external assets required).
"""

from __future__ import annotations

import os
import subprocess
import textwrap
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HOOK_TEMPLATES = ("none", "quote", "typewriter", "breaking_news", "scoreboard")
HOOK_AUDIO_SFX_CHOICES = ("none", "auto", "whoosh", "typewriter", "news_chime", "whistle")

_TEMPLATE_DEFAULT_SFX = {
    "quote": "whoosh",
    "typewriter": "typewriter",
    "breaking_news": "news_chime",
    "scoreboard": "whistle",
}


def normalize_hook_template_config(raw: dict[str, Any] | None, *, fallback_text: str = "") -> dict[str, Any]:
    """Normalize hook template configuration dictionary with safe defaults."""
    data = dict(raw or {})
    template = str(data.get("template") or "none").strip().lower()
    if template not in HOOK_TEMPLATES:
        template = "none"

    audio_sfx = str(data.get("audio_sfx") or "none").strip().lower()
    if audio_sfx not in HOOK_AUDIO_SFX_CHOICES:
        audio_sfx = "none"
    if audio_sfx == "auto":
        audio_sfx = _TEMPLATE_DEFAULT_SFX.get(template, "none")

    text = str(data.get("text") or fallback_text or "").strip()
    subtitle = str(data.get("subtitle") or data.get("author") or "").strip()
    team_a = str(data.get("team_a") or "HOME").strip()[:18]
    team_b = str(data.get("team_b") or "AWAY").strip()[:18]
    score_a = str(data.get("score_a") if data.get("score_a") is not None else "0").strip()[:6]
    score_b = str(data.get("score_b") if data.get("score_b") is not None else "0").strip()[:6]
    clock = str(data.get("clock") or "LIVE").strip()[:16]
    ticker = str(data.get("ticker") or subtitle or text).strip()

    try:
        duration = float(data.get("duration") or 3.0)
    except (TypeError, ValueError):
        duration = 3.0
    duration = max(0.5, min(duration, 15.0))

    return {
        "template": template,
        "text": text,
        "subtitle": subtitle,
        "team_a": team_a,
        "team_b": team_b,
        "score_a": score_a,
        "score_b": score_b,
        "clock": clock,
        "ticker": ticker,
        "audio_sfx": audio_sfx,
        "duration": duration,
    }


def _load_font(font_dir: str | None, size: int, *, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load the best available TrueType font from project custom_fonts or system paths."""
    candidates: list[str] = []
    if font_dir:
        if bold:
            candidates.extend([
                os.path.join(font_dir, "Montserrat-Black.ttf"),
                os.path.join(font_dir, "Anton-Regular.ttf"),
                os.path.join(font_dir, "Montserrat-Regular.ttf"),
            ])
        else:
            candidates.extend([
                os.path.join(font_dir, "Montserrat-Regular.ttf"),
                os.path.join(font_dir, "Montserrat-Black.ttf"),
            ])

    # Project root fallback & common OS fonts
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    candidates.extend([
        os.path.join(project_root, "Montserrat-Black.ttf"),
        os.path.join(project_root, "custom_fonts", "Anton-Regular.ttf"),
        os.path.join(project_root, "custom_fonts", "Montserrat-Regular.ttf"),
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ])

    for path in candidates:
        if path and os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _draw_rounded_rect(
    draw: ImageDraw.ImageDraw,
    bbox: tuple[int, int, int, int],
    radius: int,
    fill: tuple[int, int, int, int],
    outline: tuple[int, int, int, int] | None = None,
    width: int = 2,
) -> None:
    draw.rounded_rectangle(bbox, radius=radius, fill=fill, outline=outline, width=width)


def render_hook_overlay_rgba(
    width: int,
    height: int,
    config: dict[str, Any],
    *,
    t: float = 0.0,
    duration: float = 3.0,
    font_dir: str | None = None,
) -> Image.Image:
    """Render a transparent RGBA PIL image for the selected hook template at time ``t``."""
    cfg = normalize_hook_template_config(config)
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    template = cfg["template"]
    if template == "none":
        return overlay

    draw = ImageDraw.Draw(overlay)
    scale = min(width, height) / 1080.0
    title_size = max(24, int(54 * scale))
    sub_size = max(16, int(30 * scale))
    badge_size = max(16, int(26 * scale))

    font_title = _load_font(font_dir, title_size, bold=True)
    font_sub = _load_font(font_dir, sub_size, bold=False)
    font_badge = _load_font(font_dir, badge_size, bold=True)

    progress = max(0.0, min(1.0, t / max(0.25, duration)))
    headline = cfg["text"] or "WATCH THIS MOMENT"

    if template == "quote":
        # Centered editorial quote card near upper-middle safe zone
        card_w = int(width * 0.86)
        x0 = (width - card_w) // 2
        wrapped = textwrap.wrap(headline, width=max(16, int(card_w / max(12, title_size * 0.56))))[:4]
        line_h = int(title_size * 1.25)
        card_h = int(line_h * max(1, len(wrapped)) + 140 * scale)
        y0 = int(height * 0.16)
        y1 = min(height - int(40 * scale), y0 + card_h)

        _draw_rounded_rect(
            draw,
            (x0, y0, x0 + card_w, y1),
            radius=max(12, int(28 * scale)),
            fill=(15, 23, 42, 210),
            outline=(99, 102, 241, 235),
            width=max(2, int(4 * scale)),
        )
        # Accent quote mark bar on left
        bar_w = max(6, int(10 * scale))
        draw.rectangle(
            (x0 + int(24 * scale), y0 + int(28 * scale), x0 + int(24 * scale) + bar_w, y1 - int(28 * scale)),
            fill=(129, 140, 248, 255),
        )
        font_quote_mark = _load_font(font_dir, max(36, int(72 * scale)), bold=True)
        draw.text((x0 + int(48 * scale), y0 + int(10 * scale)), "“", font=font_quote_mark, fill=(165, 180, 252, 255))

        ty = y0 + int(56 * scale)
        for line in wrapped:
            draw.text((x0 + int(52 * scale), ty), line, font=font_title, fill=(255, 255, 255, 255))
            ty += line_h
        if cfg["subtitle"]:
            draw.text(
                (x0 + int(52 * scale), ty + int(10 * scale)),
                f"— {cfg['subtitle']}",
                font=font_sub,
                fill=(199, 210, 254, 245),
            )

    elif template == "typewriter":
        # Animated character reveal with blinking cursor
        reveal_ratio = min(1.0, progress / 0.78)
        visible_chars = max(1, int(round(len(headline) * reveal_ratio)))
        cursor = "|" if int(t * 4) % 2 == 0 else " "
        shown_text = headline[:visible_chars] + (cursor if visible_chars < len(headline) or int(t * 3) % 2 == 0 else "")

        box_w = int(width * 0.88)
        x0 = (width - box_w) // 2
        wrapped = textwrap.wrap(shown_text, width=max(16, int(box_w / max(12, title_size * 0.58))))[:4]
        line_h = int(title_size * 1.28)
        box_h = int(line_h * max(1, len(wrapped)) + 72 * scale)
        y0 = int(height * 0.22)
        y1 = min(height - int(40 * scale), y0 + box_h)

        _draw_rounded_rect(
            draw,
            (x0, y0, x0 + box_w, y1),
            radius=max(10, int(18 * scale)),
            fill=(10, 10, 14, 215),
            outline=(56, 189, 248, 220),
            width=max(2, int(3 * scale)),
        )
        ty = y0 + int(34 * scale)
        for line in wrapped:
            draw.text((x0 + int(34 * scale), ty), line, font=font_title, fill=(248, 250, 252, 255))
            ty += line_h

    elif template == "breaking_news":
        # Broadcast-style BREAKING NEWS header badge + lower-third headline + ticker
        pad_x = int(width * 0.05)
        banner_h = int(170 * scale)
        y_top = int(height * 0.67)
        y_bottom = min(height - int(24 * scale), y_top + banner_h)

        # Red LIVE BREAKING NEWS pill
        badge_w = int(380 * scale)
        badge_h = int(50 * scale)
        _draw_rounded_rect(
            draw,
            (pad_x, y_top - badge_h + int(6 * scale), pad_x + badge_w, y_top + int(6 * scale)),
            radius=max(6, int(10 * scale)),
            fill=(220, 38, 38, 245),
        )
        # Blinking live dot
        dot_r = max(5, int(8 * scale))
        dot_cx = pad_x + int(24 * scale)
        dot_cy = y_top - badge_h // 2 + int(6 * scale)
        dot_color = (255, 255, 255, 255) if int(t * 2.5) % 2 == 0 else (254, 202, 202, 160)
        draw.ellipse((dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r), fill=dot_color)
        draw.text(
            (dot_cx + int(18 * scale), y_top - badge_h + int(14 * scale)),
            "BREAKING NEWS",
            font=font_badge,
            fill=(255, 255, 255, 255),
        )

        # Main headline bar
        headline_h = int(105 * scale)
        draw.rectangle(
            (pad_x, y_top, width - pad_x, y_top + headline_h),
            fill=(248, 250, 252, 240),
        )
        wrapped = textwrap.wrap(headline.upper(), width=max(18, int((width - 2 * pad_x) / max(12, title_size * 0.6))))[:2]
        ty = y_top + int(14 * scale)
        for line in wrapped:
            draw.text((pad_x + int(22 * scale), ty), line, font=font_title, fill=(15, 23, 42, 255))
            ty += int(title_size * 1.05)

        # Bottom dark ticker strip
        ticker_y0 = y_top + headline_h
        ticker_y1 = min(y_bottom, ticker_y0 + int(48 * scale))
        draw.rectangle((pad_x, ticker_y0, width - pad_x, ticker_y1), fill=(15, 23, 42, 240))
        ticker_text = (cfg["ticker"] or headline).upper()
        shift = int((t * 140 * scale) % max(1, width))
        draw.text(
            (pad_x + int(20 * scale) - (shift // 3), ticker_y0 + int(10 * scale)),
            f"●  {ticker_text}   ●   {ticker_text}",
            font=font_sub,
            fill=(250, 204, 21, 255),
        )

    elif template == "scoreboard":
        # Sports broadcast scoreboard pinned near top safe margin
        board_w = int(width * 0.86)
        board_h = int(112 * scale)
        x0 = (width - board_w) // 2
        y0 = int(height * 0.06)
        x1 = x0 + board_w
        y1 = y0 + board_h

        _draw_rounded_rect(
            draw,
            (x0, y0, x1, y1),
            radius=max(10, int(20 * scale)),
            fill=(15, 23, 42, 225),
            outline=(255, 255, 255, 70),
            width=max(2, int(2 * scale)),
        )
        # Left team accent
        draw.rectangle((x0 + int(8 * scale), y0 + int(12 * scale), x0 + int(18 * scale), y1 - int(12 * scale)), fill=(59, 130, 246, 255))
        # Right team accent
        draw.rectangle((x1 - int(18 * scale), y0 + int(12 * scale), x1 - int(8 * scale), y1 - int(12 * scale)), fill=(239, 68, 68, 255))

        # Center score pill
        mid_x = (x0 + x1) // 2
        score_pill_w = int(190 * scale)
        _draw_rounded_rect(
            draw,
            (mid_x - score_pill_w // 2, y0 + int(12 * scale), mid_x + score_pill_w // 2, y1 - int(12 * scale)),
            radius=max(8, int(14 * scale)),
            fill=(30, 41, 59, 255),
            outline=(250, 204, 21, 220),
            width=max(2, int(2 * scale)),
        )
        score_str = f"{cfg['score_a']} - {cfg['score_b']}"
        score_bbox = draw.textbbox((0, 0), score_str, font=font_title)
        sw_txt = score_bbox[2] - score_bbox[0]
        draw.text((mid_x - sw_txt // 2, y0 + int(22 * scale)), score_str, font=font_title, fill=(250, 204, 21, 255))

        # Team names
        draw.text((x0 + int(34 * scale), y0 + int(32 * scale)), cfg["team_a"].upper(), font=font_badge, fill=(255, 255, 255, 255))
        tb_str = cfg["team_b"].upper()
        tb_bbox = draw.textbbox((0, 0), tb_str, font=font_badge)
        tb_w = tb_bbox[2] - tb_bbox[0]
        draw.text((x1 - int(34 * scale) - tb_w, y0 + int(32 * scale)), tb_str, font=font_badge, fill=(255, 255, 255, 255))

        # Clock / match label under scoreboard
        if cfg["clock"]:
            clock_w = int(140 * scale)
            clock_h = int(34 * scale)
            _draw_rounded_rect(
                draw,
                (mid_x - clock_w // 2, y1 - int(4 * scale), mid_x + clock_w // 2, y1 + clock_h),
                radius=max(6, int(10 * scale)),
                fill=(220, 38, 38, 235),
            )
            cl_bbox = draw.textbbox((0, 0), cfg["clock"], font=font_badge)
            cl_w = cl_bbox[2] - cl_bbox[0]
            draw.text((mid_x - cl_w // 2, y1 + int(2 * scale)), cfg["clock"], font=font_badge, fill=(255, 255, 255, 255))

        # Optional caption banner beneath scoreboard if text provided
        if cfg["text"]:
            cap_y = y1 + int(50 * scale)
            cap_bbox = draw.textbbox((0, 0), cfg["text"], font=font_sub)
            cap_w = min(board_w, (cap_bbox[2] - cap_bbox[0]) + int(40 * scale))
            _draw_rounded_rect(
                draw,
                (mid_x - cap_w // 2, cap_y, mid_x + cap_w // 2, cap_y + int(46 * scale)),
                radius=max(6, int(12 * scale)),
                fill=(15, 23, 42, 190),
            )
            draw.text(
                (mid_x - (cap_bbox[2] - cap_bbox[0]) // 2, cap_y + int(8 * scale)),
                cfg["text"][:48],
                font=font_sub,
                fill=(255, 255, 255, 255),
            )

    return overlay


def composite_hook_overlay_bgr(
    frame_bgr: np.ndarray,
    config: dict[str, Any],
    *,
    t: float = 0.0,
    duration: float = 3.0,
    font_dir: str | None = None,
) -> np.ndarray:
    """Alpha-composite a hook template overlay onto a BGR OpenCV video frame."""
    cfg = normalize_hook_template_config(config)
    if cfg["template"] == "none":
        return frame_bgr

    h, w = frame_bgr.shape[:2]
    overlay_rgba = render_hook_overlay_rgba(w, h, cfg, t=t, duration=duration, font_dir=font_dir)
    ov = np.array(overlay_rgba, dtype=np.uint8)
    alpha = ov[:, :, 3:4].astype(np.float32) / 255.0
    if float(alpha.max()) <= 0.0:
        return frame_bgr

    # Convert overlay RGB -> BGR and alpha blend
    ov_bgr = ov[:, :, [2, 1, 0]].astype(np.float32)
    base = frame_bgr.astype(np.float32)
    blended = ov_bgr * alpha + base * (1.0 - alpha)
    return np.clip(blended, 0, 255).astype(np.uint8)


def apply_hook_template_to_video(
    input_video: str,
    output_video: str,
    config: dict[str, Any],
    *,
    video_encoder: dict[str, Any] | None = None,
    font_dir: str | None = None,
) -> str:
    """Render hook template overlay onto a silent/video clip and write to ``output_video``."""
    cfg = normalize_hook_template_config(config)
    if cfg["template"] == "none":
        return input_video

    cap = cv2.VideoCapture(input_video)
    if not cap.isOpened():
        raise RuntimeError(f"Tidak dapat membuka video hook: {input_video}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    if fps <= 0:
        fps = 30.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    duration = max(0.5, total_frames / fps)

    from . import ffmpeg_utils

    enc = video_encoder or ffmpeg_utils.detect_video_encoder()
    writer = ffmpeg_utils.open_ffmpeg_video_writer(output_video, width, height, fps, enc)

    # Static templates can be cached once instead of re-rendering PIL per frame
    static_template = cfg["template"] == "quote"
    cached_ov_bgr = None
    cached_alpha = None
    if static_template:
        ov_rgba = np.array(render_hook_overlay_rgba(width, height, cfg, t=0.0, duration=duration, font_dir=font_dir))
        cached_alpha = ov_rgba[:, :, 3:4].astype(np.float32) / 255.0
        cached_ov_bgr = ov_rgba[:, :, [2, 1, 0]].astype(np.float32)

    frame_idx = 0
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            t = frame_idx / fps
            if static_template and cached_ov_bgr is not None and cached_alpha is not None:
                blended = cached_ov_bgr * cached_alpha + frame.astype(np.float32) * (1.0 - cached_alpha)
                out_frame = np.clip(blended, 0, 255).astype(np.uint8)
            else:
                out_frame = composite_hook_overlay_bgr(frame, cfg, t=t, duration=duration, font_dir=font_dir)
            writer.write(out_frame)
            frame_idx += 1
    finally:
        cap.release()
        writer.release()

    return output_video


def synthesize_hook_audio_sfx(
    sfx_name: str,
    output_wav: str,
    *,
    duration: float = 2.0,
) -> str | None:
    """
    Generate a clean audio hook SFX WAV file using FFmpeg lavfi synthesis.
    No external audio downloads are required.
    """
    sfx = str(sfx_name or "none").strip().lower()
    if sfx in ("none", ""):
        return None

    dur = max(0.4, min(float(duration), 6.0))
    if sfx == "whoosh":
        expr = f"anoisesrc=d={dur:.2f}:c=pink:a=0.35,bandpass=f=700:w=500,afade=t=in:st=0:d=0.2,afade=t=out:st={max(0.1, dur - 0.35):.2f}:d=0.35"
    elif sfx == "typewriter":
        expr = f"aevalsrc='0.35*sin(2*PI*1800*t)*lt(mod(t,0.12),0.025)':d={dur:.2f},afade=t=out:st={max(0.1, dur - 0.25):.2f}:d=0.25"
    elif sfx == "news_chime":
        expr = f"aevalsrc='0.25*sin(2*PI*880*t)*lt(t,0.22)+0.25*sin(2*PI*1174.66*t)*between(t,0.22,0.55)+0.2*sin(2*PI*1318.5*t)*between(t,0.55,1.0)':d={min(dur, 1.2):.2f},afade=t=out:st=0.85:d=0.3"
    elif sfx == "whistle":
        expr = f"aevalsrc='0.28*sin(2*PI*(2750+90*sin(2*PI*28*t))*t)':d={min(dur, 0.9):.2f},afade=t=in:st=0:d=0.05,afade=t=out:st=0.6:d=0.28"
    else:
        return None

    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", expr,
        "-ar", "48000", "-ac", "2",
        output_wav,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return output_wav if os.path.isfile(output_wav) else None
