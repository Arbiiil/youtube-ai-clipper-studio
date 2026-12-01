"""
clipping.studio.motion_tracking — Action / Ball Motion-Centroid Tracking

Tracks the center of high-motion activity (such as a ball, player sprint, or
clutch play in sports matches) using OpenCV frame differencing + weighted
motion centroids so 9:16 vertical framing automatically follows the action
("Highlight yang ngikutin bolanya") even when no faces are visible.
"""

from __future__ import annotations

import cv2
import numpy as np


class ActionMotionTracker:
    """Stateful lightweight motion-centroid tracker for sports & action clips."""

    def __init__(
        self,
        frame_width: int,
        frame_height: int,
        *,
        downscale_width: int = 320,
        motion_threshold: int = 24,
        min_active_ratio: float = 0.0015,
    ) -> None:
        self.frame_width = max(1, int(frame_width))
        self.frame_height = max(1, int(frame_height))
        self.downscale_width = max(64, int(downscale_width))
        self.motion_threshold = max(5, int(motion_threshold))
        self.min_active_ratio = max(0.0001, float(min_active_ratio))
        self._prev_gray: np.ndarray | None = None
        self._last_cx: float = self.frame_width / 2.0
        self._last_cy: float = self.frame_height / 2.0

    def reset(self) -> None:
        self._prev_gray = None
        self._last_cx = self.frame_width / 2.0
        self._last_cy = self.frame_height / 2.0

    def update(self, frame_bgr: np.ndarray) -> tuple[float, float, tuple[float, float, float, float] | None]:
        """
        Process a BGR frame and return ``(cx, cy, bounding_box)`` in full-frame pixels.

        Returns the previous smoothed centroid and ``None`` box when there is
        insufficient motion (e.g., first frame or static replay).
        """
        h, w = frame_bgr.shape[:2]
        scale = min(1.0, self.downscale_width / max(1, w))
        small_w = max(16, int(round(w * scale)))
        small_h = max(16, int(round(h * scale)))

        small = cv2.resize(frame_bgr, (small_w, small_h), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (5, 5), 0)

        if self._prev_gray is None or self._prev_gray.shape != gray.shape:
            self._prev_gray = gray
            return self._last_cx, self._last_cy, None

        diff = cv2.absdiff(self._prev_gray, gray)
        self._prev_gray = gray

        _, mask = cv2.threshold(diff, self.motion_threshold, 255, cv2.THRESH_BINARY)
        # Ignore top/bottom broadcast HUD bars (top 10% scoreboard, bottom 8% ticker)
        top_cut = int(small_h * 0.10)
        bot_cut = int(small_h * 0.92)
        if bot_cut > top_cut:
            mask[:top_cut, :] = 0
            mask[bot_cut:, :] = 0

        active_pixels = int(np.count_nonzero(mask))
        total_pixels = max(1, small_w * small_h)
        if (active_pixels / total_pixels) < self.min_active_ratio:
            return self._last_cx, self._last_cy, None

        # Compute motion-weighted centroid + bounding box of strongest motion cluster
        weights = (diff.astype(np.float32) * (mask > 0)).astype(np.float32)
        weight_sum = float(weights.sum())
        if weight_sum <= 0.0:
            return self._last_cx, self._last_cy, None

        ys, xs = np.indices(weights.shape, dtype=np.float32)
        cx_small = float((xs * weights).sum() / weight_sum)
        cy_small = float((ys * weights).sum() / weight_sum)

        inv_scale_x = w / float(small_w)
        inv_scale_y = h / float(small_h)
        cx = max(0.0, min(float(w), cx_small * inv_scale_x))
        cy = max(0.0, min(float(h), cy_small * inv_scale_y))

        nz_y, nz_x = np.nonzero(mask)
        x1 = float(nz_x.min()) * inv_scale_x
        y1 = float(nz_y.min()) * inv_scale_y
        x2 = float(nz_x.max()) * inv_scale_x
        y2 = float(nz_y.max()) * inv_scale_y

        self._last_cx = cx
        self._last_cy = cy
        return cx, cy, (x1, y1, x2, y2)


def detect_high_action_windows(
    video_path: str,
    *,
    num_windows: int = 5,
    window_duration: float = 12.0,
    sample_step: float = 0.5,
) -> list[dict[str, float]]:
    """
    Fallback visual-action scorer for sports videos with sparse or no commentary.
    Samples motion energy across the video and returns top non-overlapping
    high-action windows sorted chronologically.
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return []

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    total_dur = (total_frames / fps) if fps > 0 and total_frames > 0 else 0.0
    if total_dur <= 2.0:
        cap.release()
        return []

    samples: list[tuple[float, float]] = []
    prev_gray = None
    t = 0.0
    step = max(0.25, float(sample_step))
    try:
        while t < total_dur:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ret, frame = cap.read()
            if not ret:
                break
            small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            if prev_gray is not None:
                diff = cv2.absdiff(prev_gray, gray)
                energy = float(diff.mean())
                samples.append((t, energy))
            prev_gray = gray
            t += step
    finally:
        cap.release()

    if not samples:
        return []

    # Score candidate windows centered around peak energy timestamps
    ranked = sorted(samples, key=lambda item: item[1], reverse=True)
    selected: list[dict[str, float]] = []
    half = max(3.0, window_duration / 2.0)

    for peak_t, energy in ranked:
        if len(selected) >= max(1, int(num_windows)):
            break
        start = max(0.0, round(peak_t - half, 2))
        end = min(round(total_dur, 2), round(peak_t + half, 2))
        if end - start < 3.0:
            continue
        overlaps = any(not (end <= s["start_time"] or start >= s["end_time"]) for s in selected)
        if overlaps:
            continue
        selected.append({
            "start_time": start,
            "end_time": end,
            "motion_energy": round(energy, 3),
        })

    selected.sort(key=lambda item: item["start_time"])
    return selected
