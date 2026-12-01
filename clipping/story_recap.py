"""
clipping.story_recap — Narrative Story Recap Engine ("Video panjang jadi satu cerita")

Summarizes a long-form video into a single cohesive short-form story video with:
  1. AI-generated narrative recap script & beat-to-timestamp scene mapping
  2. AI narrator audio + word-level subtitle timings via ``clipping.voiceover`` (edge-tts)
  3. Vertically framed source scenes stitched to match narration beats
  4. Burned-in karaoke/recap subtitles, optional BGM ducking, and 5-platform metadata
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from typing import Any

import cv2

from . import metadata as metadata_mod
from . import studio
from . import voiceover as voiceover_mod


DEFAULT_RECAP_VOICE = {
    "id": "id-ID-ArdiNeural",
    "en": "en-US-GuyNeural",
}


def build_story_recap_prompt(transcript: str, *, language: str = "id", target_duration: int = 60) -> str:
    """Build the structured JSON prompt for narrative story recap generation."""
    target_sec = max(25, min(int(target_duration or 60), 120))
    target_words = max(60, int(target_sec * 2.3))
    lang_label = "Bahasa Indonesia yang mengalir, dramatis, dan enak didengar" if language == "id" else "engaging, fast-paced English storytelling"

    return f"""Kamu adalah penulis naskah Story Recap profesional untuk TikTok, Reels, dan YouTube Shorts.

Tugasmu adalah meringkas seluruh video panjang di bawah ini menjadi SATU cerita pendek yang utuh, runtut (Hook pembuka -> Konflik/Inti -> Klimaks/Resolusi), dengan gaya narasi {lang_label}.

TARGET DURASI NARASI: sekitar {target_sec} detik (~{target_words} kata total).
Bagi cerita menjadi 4 sampai 8 beat kronologis. Setiap beat wajib memilih potongan adegan video asli (`start_time` dan `end_time` dalam detik dari transkrip) yang visualnya cocok saat kalimat narasi beat tersebut dibacakan.

Kembalikan HANYA JSON valid berbentuk object dengan struktur:
{{
  "title_indonesia": "Judul singkat menarik dalam Bahasa Indonesia (<= 90 karakter)",
  "title_inggris": "Catchy short English title (<= 90 karakter)",
  "hastag": "#storyrecap #recap #shorts",
  "description_hook": "1 kalimat pembuka English untuk deskripsi",
  "description_context": "1 kalimat konteks English tentang isi cerita",
  "tiktok_title_id": "Judul TikTok Indonesia yang jelas",
  "tiktok_caption_id": "Caption singkat Bahasa Indonesia",
  "tiktok_caption": "Short catchy English caption",
  "keyword_tags": ["story recap", "summary", "shorts", "viral story", "highlights"],
  "bgm_mood": "epic",
  "alasan": "Ringkasan alur cerita dan kenapa menarik ditonton sampai selesai",
  "beats": [
    {{
      "narration": "Kalimat narasi beat ini...",
      "start_time": 12.0,
      "end_time": 24.0
    }}
  ]
}}

Transkrip video:
{transcript[:28000]}
"""


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = str(raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Story recap AI response must be a JSON object.")
    return parsed


def normalize_recap_plan(raw_plan: dict[str, Any], *, video_duration: float = 0.0) -> dict[str, Any]:
    """Validate and normalize a Story Recap plan and its narrative beats."""
    plan = dict(raw_plan or {})
    raw_beats = plan.get("beats") or []
    clean_beats: list[dict[str, Any]] = []

    for idx, beat in enumerate(raw_beats):
        if not isinstance(beat, dict):
            continue
        narration = " ".join(str(beat.get("narration") or "").split()).strip()
        if not narration:
            continue
        try:
            st = max(0.0, float(beat.get("start_time", idx * 10.0)))
        except (TypeError, ValueError):
            st = float(idx * 10.0)
        try:
            en = float(beat.get("end_time", st + 8.0))
        except (TypeError, ValueError):
            en = st + 8.0
        if video_duration > 0:
            st = min(st, max(0.0, video_duration - 2.0))
            en = min(en, video_duration)
        if en <= st + 1.0:
            en = st + 6.0
            if video_duration > 0:
                en = min(en, video_duration)
        clean_beats.append({
            "narration": narration,
            "start_time": round(st, 2),
            "end_time": round(en, 2),
        })

    if not clean_beats:
        fallback_end = min(30.0, video_duration) if video_duration > 0 else 30.0
        clean_beats = [{
            "narration": str(plan.get("alasan") or plan.get("title_indonesia") or "Berikut rangkuman momen paling penting dari video ini."),
            "start_time": 0.0,
            "end_time": max(4.0, round(fallback_end, 2)),
        }]

    narration_script = " ".join(b["narration"] for b in clean_beats).strip()
    total_start = clean_beats[0]["start_time"]
    total_end = clean_beats[-1]["end_time"]

    plan.setdefault("rank", 1)
    plan.setdefault("viral_score", 88)
    plan.setdefault("title_indonesia", "Ringkasan Cerita Lengkap")
    plan.setdefault("title_inggris", "Full Story Recap")
    plan.setdefault("hastag", "#storyrecap #recap #shorts")
    plan.setdefault("description_hook", "Here is the entire story summarized in one minute.")
    plan.setdefault("description_context", "A narrated recap covering every key turning point.")
    plan.setdefault("tiktok_title_id", plan["title_indonesia"])
    plan.setdefault("tiktok_caption_id", f"{plan['title_indonesia']} — versi ringkas!")
    plan.setdefault("tiktok_caption", f"{plan['title_inggris']} in 60 seconds!")
    plan.setdefault("keyword_tags", ["story recap", "recap", "summary", "shorts", "narrator"])
    plan.setdefault("bgm_mood", "epic")
    plan.setdefault("alasan", "Story recap naratif dari keseluruhan video.")
    plan["start_time"] = total_start
    plan["end_time"] = max(total_end, total_start + 5.0)
    plan["beats"] = clean_beats
    plan["narration_script"] = narration_script

    normalized = metadata_mod.normalize_and_validate([plan])
    return normalized[0] if normalized else plan


def generate_story_recap_plan(transcript: str, cfg, *, video_duration: float = 0.0) -> dict[str, Any]:
    """Generate a structured Story Recap plan using the configured AI provider."""
    lang = str(getattr(cfg, "recap_lang", None) or getattr(cfg, "voiceover_lang", "id") or "id")
    target_dur = int(getattr(cfg, "recap_duration", 60) or 60)
    prompt = build_story_recap_prompt(transcript, language=lang, target_duration=target_dur)
    provider = str(getattr(cfg, "ai_provider", "gemini") or "gemini").lower()

    raw_text = ""
    if provider == "gemini":
        from google import genai
        from google.genai import types

        api_key = getattr(cfg, "api_key_gemini", "") or os.environ.get("GOOGLE_API_KEY", "")
        if not api_key:
            raise ValueError("GOOGLE_API_KEY diperlukan untuk mode Story Recap.")
        client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        model_name = getattr(cfg, "gemini_model", "gemini-4-hydrogen")
        resp = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.6,
            ),
        )
        raw_text = getattr(resp, "text", "") or ""
    elif provider == "nvidia":
        from openai import OpenAI

        api_key = getattr(cfg, "api_key_nvidia", "") or os.environ.get("NVIDIA_API_KEY", "")
        if not api_key:
            raise ValueError("NVIDIA_API_KEY diperlukan untuk mode Story Recap.")
        client = OpenAI(base_url="https://integrate.api.nvidia.com/v1", api_key=api_key)
        resp = client.chat.completions.create(
            model=getattr(cfg, "nvidia_model", "deepseek-ai/deepseek-v4-pro"),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.6,
        )
        raw_text = (resp.choices[0].message.content or "") if resp.choices else ""
    else:
        from openai import OpenAI

        base_url = getattr(cfg, "vllm_base_url", None) or os.environ.get("VLLM_BASE_URL", "http://127.0.0.1:8001/v1")
        api_key = getattr(cfg, "vllm_api_key", None) or os.environ.get("VLLM_API_KEY", "EMPTY")
        client = OpenAI(base_url=base_url, api_key=api_key)
        resp = client.chat.completions.create(
            model=getattr(cfg, "vllm_model", "default"),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.6,
        )
        raw_text = (resp.choices[0].message.content or "") if resp.choices else ""

    parsed = _extract_json_object(raw_text)
    return normalize_recap_plan(parsed, video_duration=video_duration)


def _probe_audio_duration(audio_path: str) -> float:
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", audio_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        return max(1.0, float((res.stdout or "").strip()))
    except ValueError:
        return 30.0


def render_story_recap(
    plan: dict[str, Any],
    cfg,
    video_encoder: dict[str, Any],
) -> dict[str, Any]:
    """
    Render a complete Story Recap video:
      - Synthesize narrator audio & word-level subtitles
      - Stitch vertically framed beat clips matching the total narration duration
      - Burn in karaoke/recap subtitles + optional BGM ducking + optional hook template
      - Generate thumbnail and return manifest item
    """
    lang = str(getattr(cfg, "recap_lang", None) or getattr(cfg, "voiceover_lang", "id") or "id")
    voice = getattr(cfg, "recap_voice", None) or getattr(cfg, "voiceover_voice", None) or DEFAULT_RECAP_VOICE.get(lang, "id-ID-ArdiNeural")
    rasio = getattr(cfg, "pilihan_rasio", "9:16")

    narration_script = str(plan.get("narration_script") or "").strip()
    if not narration_script:
        narration_script = " ".join(b.get("narration", "") for b in plan.get("beats", [])).strip()

    audio_path, vo_segments = voiceover_mod.synthesize_voice(
        narration_script, voice, cfg.outputs_dir, "story_recap"
    )
    narration_duration = _probe_audio_duration(audio_path)

    cap = cv2.VideoCapture(cfg.file_video_asli)
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1920
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1080
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    src_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    src_dur = (src_frames / src_fps) if src_fps > 0 and src_frames > 0 else narration_duration
    cap.release()

    beats = plan.get("beats") or [{"narration": narration_script, "start_time": 0.0, "end_time": min(src_dur, narration_duration)}]
    total_chars = max(1, sum(len(b.get("narration", "")) for b in beats))

    beat_files: list[str] = []
    studio.siapkan_font_tipografi(cfg)

    for idx, beat in enumerate(beats):
        weight = max(1, len(beat.get("narration", ""))) / float(total_chars)
        alloc_dur = max(2.0, narration_duration * weight)
        st = max(0.0, float(beat.get("start_time", 0.0)))
        en = min(src_dur, st + alloc_dur)
        if en <= st + 1.0:
            st = max(0.0, min(src_dur - 2.0, idx * 4.0))
            en = min(src_dur, st + max(2.0, alloc_dur))

        beat_silent = os.path.join(cfg.outputs_dir, f"_recap_beat_{idx}.mp4")
        studio.buat_video_hybrid(
            cfg.file_video_asli,
            beat_silent,
            st,
            en,
            rasio,
            cfg,
            label=f"StoryRecap Beat {idx + 1}/{len(beats)}",
        )
        beat_files.append(beat_silent)

    # Concatenate beat silent videos cleanly
    concat_list = os.path.join(cfg.outputs_dir, "_recap_concat.txt")
    with open(concat_list, "w", encoding="utf-8") as f:
        for bf in beat_files:
            escaped = os.path.abspath(bf).replace("\\", "/").replace("'", "'\\''")
            f.write(f"file '{escaped}'\n")

    stitched_silent = os.path.join(cfg.outputs_dir, "_recap_stitched.mp4")
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", concat_list,
            "-c", "copy", stitched_silent,
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # Apply optional hook template overlay on the opening frames if configured
    hook_tpl_cfg = studio.normalize_hook_template_config(
        plan.get("hook_template_config") or {
            "template": getattr(cfg, "hook_template", "none"),
            "text": getattr(cfg, "hook_template_text", "") or plan.get("title_indonesia", ""),
            "subtitle": getattr(cfg, "hook_template_subtitle", ""),
            "audio_sfx": getattr(cfg, "hook_audio_sfx", "none"),
        },
        fallback_text=plan.get("title_indonesia", "Story Recap"),
    )
    if hook_tpl_cfg["template"] != "none":
        overlay_out = os.path.join(cfg.outputs_dir, "_recap_overlay.mp4")
        studio.apply_hook_template_to_video(
            stitched_silent, overlay_out, hook_tpl_cfg,
            video_encoder=video_encoder, font_dir=cfg.font_dir,
        )
        if os.path.exists(overlay_out):
            os.replace(overlay_out, stitched_silent)

    # Build ASS subtitles from edge-tts word-level segments
    ass_path = os.path.join(cfg.outputs_dir, "_recap_subs.ass")
    vf_parts: list[str] = []
    if not getattr(cfg, "no_subs", False) and vo_segments:
        studio.buat_file_ass(
            vo_segments,
            0.0,
            narration_duration,
            ass_path,
            rasio,
            cfg,
            typography_plan=[],
            gunakan_advanced=False,
            source_dim=(src_w, src_h),
        )
        esc_ass = studio.escape_ffmpeg_filter_value(os.path.abspath(ass_path))
        esc_fonts = studio.escape_ffmpeg_filter_value(os.path.abspath(cfg.font_dir))
        vf_parts.append(f"subtitles={esc_ass}:fontsdir={esc_fonts}")

    out_vid = os.path.join(cfg.outputs_dir, "story_recap_ready.mp4")
    out_thm = os.path.join(cfg.outputs_dir, "thumbnail_story_recap.jpg")

    # Optional BGM ducking behind AI narrator
    file_bgm = None
    if getattr(cfg, "use_auto_bgm", True):
        bgm_mood = plan.get("bgm_mood", "epic")
        bgm_dir = getattr(cfg, "bgm_dir", os.path.join(cfg.base_dir, "assets", "bgm"))
        file_bgm = studio.get_local_bgm_file(bgm_mood, bgm_dir) or studio.get_local_bgm_file("chill", bgm_dir)

    mp4_args = studio.get_mp4_encode_args(video_encoder, fps=30)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-stream_loop", "-1", "-i", stitched_silent, "-i", audio_path]

    if file_bgm:
        bgm_filter = studio.build_bgm_filter(
            getattr(cfg, "bgm_mode", "ducking"),
            getattr(cfg, "bgm_base_volume", 0.2),
            audio_input_voc="[1:a]",
            audio_input_bgm="[2:a]",
        )
        cmd += ["-stream_loop", "-1", "-i", file_bgm, "-filter_complex", bgm_filter, "-map", "0:v:0", "-map", "[a_out]"]
    else:
        cmd += ["-map", "0:v:0", "-map", "1:a:0"]

    if vf_parts:
        cmd += ["-vf", ",".join(vf_parts)]
    cmd += ["-t", f"{narration_duration:.2f}"] + mp4_args + [out_vid]

    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # Thumbnail
    try:
        studio.buat_thumbnail(out_vid, plan.get("title_indonesia") or "Story Recap", out_thm, cfg)
    except Exception:
        pass

    # Cleanup temp files
    for tmp in [*beat_files, concat_list, stitched_silent, ass_path]:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass

    return {
        "rank": 1,
        "status": "success",
        "mode": "story_recap",
        "ratio": rasio,
        "viral_score": plan.get("viral_score", 88),
        "video_path": out_vid,
        "output_file": out_vid,
        "video_exists": os.path.isfile(out_vid),
        "thumbnail_path": out_thm if os.path.isfile(out_thm) else None,
        "title_indonesia": plan.get("title_indonesia", "Story Recap"),
        "title_inggris": plan.get("title_inggris", "Story Recap"),
        "youtube_title_final": plan.get("youtube_title_final", plan.get("title_inggris", "")),
        "youtube_description_final": plan.get("youtube_description_final", ""),
        "youtube_tags_final": plan.get("youtube_tags_final", []),
        "tiktok_caption_final": plan.get("tiktok_caption_final", ""),
        "platform_captions": plan.get("platform_captions", metadata_mod.build_platform_captions(plan)),
        "hastag": plan.get("hastag", ""),
        "start_time": 0.0,
        "end_time": round(narration_duration, 2),
        "duration": round(narration_duration, 2),
        "alasan": plan.get("alasan", ""),
        "narration_script": narration_script,
        "beats": beats,
        "hook_template_config": hook_tpl_cfg,
    }
