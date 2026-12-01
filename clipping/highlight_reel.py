"""
clipping.highlight_reel — Sports / Action Highlight Reel Helpers

Supports Mager Klip's Highlight Reel mode ("Highlight yang ngikutin bolanya"):
  - Specialized AI prompt addendum focused on goals, saves, clutch plays, and score turns
  - Visual motion-energy fallback when commentary transcripts are sparse/absent
  - Optional compilation of rendered highlights into a single ``highlight_reel_ready.mp4``
"""

from __future__ import annotations

import os
import subprocess
from typing import Any

from . import metadata as metadata_mod
from . import studio


def get_highlight_reel_prompt_addendum(cfg=None) -> str:
    """Return sports/action curation instructions appended only in highlight_reel mode."""
    team_a = getattr(cfg, "scoreboard_team_a", "") if cfg else ""
    team_b = getattr(cfg, "scoreboard_team_b", "") if cfg else ""
    match_hint = f"\n- Pertandingan: {team_a} vs {team_b}." if (team_a and team_b and (team_a != "HOME" or team_b != "AWAY")) else ""
    return f"""

MODE KHUSUS — HIGHLIGHT REEL OLAHRAGA & AKSI (WAJIB):
- Prioritaskan momen aksi paling krusial: gol, penyelamatan gemilang (save), peluang berbahaya, pelanggaran dramatis, comeback, selebrasi, atau clutch play.{match_hint}
- Abaikan momen bola mati yang lambat, jeda panjang, atau obrolan datar tanpa aksi.
- Potong tepat mulai dari build-up singkat (2-4 detik sebelum aksi puncak) hingga reaksi/selebrasi selesai.
- Berikan skor viral lebih tinggi (85-100) untuk gol penentu, penyelamatan krusial, dan momen dramatis.
"""


def build_action_fallback_clips(
    video_path: str,
    *,
    num_clips: int = 5,
    window_duration: float = 18.0,
    cfg=None,
) -> list[dict[str, Any]]:
    """
    Build valid highlight clip entries from OpenCV motion peaks when a sports
    video has little or no spoken transcript.
    """
    windows = studio.detect_high_action_windows(
        video_path,
        num_windows=max(1, int(num_clips)),
        window_duration=window_duration,
    )
    clips: list[dict[str, Any]] = []
    for idx, win in enumerate(windows, start=1):
        st = float(win["start_time"])
        en = float(win["end_time"])
        energy = float(win.get("motion_energy", 0.0))
        viral = min(98, max(75, int(76 + min(22.0, energy * 1.2))))
        clips.append({
            "rank": idx,
            "viral_score": viral,
            "start_time": st,
            "end_time": en,
            "hook_start_time": st,
            "hook_end_time": min(en, round(st + float(getattr(cfg, "durasi_hook", 3) or 3), 2)),
            "bgm_mood": "epic",
            "typography_plan": [],
            "broll_list": [],
            "recommended_visual_broll_hook": [],
            "title_indonesia": f"Momen Aksi Terbaik #{idx}",
            "title_inggris": f"Top Action Highlight #{idx}",
            "hastag": "#highlights #sports #action",
            "description_hook": "Do not blink during this clutch play.",
            "description_context": "Auto-detected peak action moment with dynamic vertical framing.",
            "keyword_tags": ["highlights", "sports", "action", "clutch", "reel"],
            "tiktok_title_id": f"Momen Paling Gila #{idx} di Pertandingan Ini",
            "tiktok_caption_id": f"Aksi terbaik #{idx} yang wajib ditonton ulang!",
            "tiktok_caption": f"Clutch highlight #{idx} — watch till the end!",
            "alasan": f"Puncak intensitas gerak terdeteksi otomatis (energy={energy:.2f}).",
            "hook_v2": {"enabled": False, "items": [], "transition": {"type": "white_flash"}},
            "keep_segments": [{"start_time": st, "end_time": en}],
        })
    return metadata_mod.normalize_and_validate(clips) if clips else []


def compile_highlight_reel(
    render_manifest: list[dict[str, Any]],
    cfg,
    video_encoder: dict[str, Any],
) -> dict[str, Any] | None:
    """
    Concatenate rendered highlight clips into one compiled ``highlight_reel_ready.mp4``.
    Returns a manifest entry for the compiled reel or ``None`` if fewer than 2 valid clips exist.
    """
    valid_entries = [
        e for e in sorted(render_manifest, key=lambda x: x.get("rank", 999))
        if e.get("status") == "success" and e.get("video_exists") and os.path.isfile(e.get("output_file") or e.get("video_path") or "")
    ]
    if len(valid_entries) < 2:
        return None

    concat_list = os.path.join(cfg.outputs_dir, "_highlight_reel_concat.txt")
    with open(concat_list, "w", encoding="utf-8") as f:
        for entry in valid_entries:
            vpath = os.path.abspath(entry.get("output_file") or entry["video_path"]).replace("\\", "/").replace("'", "'\\''")
            f.write(f"file '{vpath}'\n")

    out_vid = os.path.join(cfg.outputs_dir, "highlight_reel_ready.mp4")
    out_thm = os.path.join(cfg.outputs_dir, "thumbnail_highlight_reel.jpg")
    mp4_args = studio.get_mp4_encode_args(video_encoder, fps=30)

    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", concat_list,
            *mp4_args, out_vid,
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    if os.path.exists(concat_list):
        try:
            os.remove(concat_list)
        except OSError:
            pass

    total_dur = round(sum(float(e.get("duration") or 0.0) for e in valid_entries), 2)
    top = valid_entries[0]
    try:
        studio.buat_thumbnail(out_vid, "FULL HIGHLIGHT REEL", out_thm, cfg)
    except Exception:
        pass

    compiled_meta = {
        "rank": 0,
        "status": "success",
        "mode": "highlight_reel_compiled",
        "ratio": getattr(cfg, "pilihan_rasio", "9:16"),
        "viral_score": max(int(e.get("viral_score") or 0) for e in valid_entries),
        "video_path": out_vid,
        "output_file": out_vid,
        "video_exists": os.path.isfile(out_vid),
        "thumbnail_path": out_thm if os.path.isfile(out_thm) else None,
        "title_indonesia": f"Kompilasi Highlight Reel ({len(valid_entries)} Momen)",
        "title_inggris": f"Full Highlight Reel ({len(valid_entries)} Top Moments)",
        "youtube_title_final": f"Full Highlight Reel ({len(valid_entries)} Top Moments)",
        "youtube_description_final": top.get("youtube_description_final", ""),
        "youtube_tags_final": top.get("youtube_tags_final", []),
        "tiktok_caption_final": top.get("tiktok_caption_final", ""),
        "hastag": top.get("hastag", "#highlights #sports"),
        "start_time": valid_entries[0].get("start_time", 0.0),
        "end_time": valid_entries[-1].get("end_time", total_dur),
        "duration": total_dur,
        "alasan": f"Kompilasi otomatis dari {len(valid_entries)} momen terbaik.",
    }
    compiled_meta["platform_captions"] = metadata_mod.build_platform_captions(compiled_meta)
    return compiled_meta
