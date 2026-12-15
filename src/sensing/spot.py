"""Locate a red laser spot from paired OFF/ON frames of a stationary scene.

This is image analysis only; it does not switch or control a laser. The camera
and scene must stay still between frames. A missing or ambiguous spot returns
None rather than inventing a successful pointing observation.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from src.sensing.calib import Point


@dataclass(frozen=True)
class SpotObservation:
    point: Point
    area_px: int
    red_rise_sum: int


def detect_red_spot(
    off_bgr: np.ndarray,
    on_bgr: np.ndarray,
    roi: tuple[int, int, int, int],
    *,
    min_red_rise: int = 25,
    min_red_excess: int = 8,
    min_area_px: int = 2,
    max_area_px: int = 120,
) -> SpotObservation | None:
    """Return the unique compact red-increase blob in the image ROI."""
    if (
        off_bgr.shape != on_bgr.shape
        or off_bgr.ndim != 3
        or off_bgr.shape[2] != 3
        or off_bgr.dtype != np.uint8
        or on_bgr.dtype != np.uint8
    ):
        raise ValueError("OFF and ON frames must be matching uint8 BGR images")
    height, width = off_bgr.shape[:2]
    x1, y1, x2, y2 = roi
    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
        raise ValueError("ROI must be inside the frame")
    off = off_bgr[y1:y2, x1:x2].astype(np.int16)
    on = on_bgr[y1:y2, x1:x2].astype(np.int16)
    rise = on - off
    red_excess = rise[:, :, 2] - np.maximum(rise[:, :, 0], rise[:, :, 1])
    mask = ((rise[:, :, 2] >= min_red_rise) & (red_excess >= min_red_excess)).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    candidates = []
    for component in range(1, count):
        area = int(stats[component, cv2.CC_STAT_AREA])
        if not min_area_px <= area <= max_area_px:
            continue
        ys, xs = np.nonzero(labels == component)
        weights = rise[ys, xs, 2].astype(np.float64)
        score = int(weights.sum())
        candidates.append((score, area, float(np.average(xs, weights=weights)), float(np.average(ys, weights=weights))))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    if len(candidates) > 1 and candidates[1][0] >= 0.6 * candidates[0][0]:
        return None
    score, area, cx, cy = candidates[0]
    return SpotObservation(Point(x1 + cx, y1 + cy), area, score)


def detect_spot_on_ball(
    off_bgr: np.ndarray,
    on_bgr: np.ndarray,
    ball_u: float,
    ball_v: float,
    ball_r: float,
    *,
    min_red_rise: int = 12,
    min_red_excess: int = 6,
    min_area_px: int = 3,
    disk_ratio: float = 1.15,
) -> SpotObservation | None:
    """Faint laser dot on the ball's felt.

    Rig 2026-12-15 11:3x: the dot at the ball's lower edge rose only 30-43 in red while the room
    lights added horizontal bands of 15-20 to every channel, so the frame-wide pass missed it for
    4 frames in a row. Here the band is removed by subtracting each row's median rise, and only
    the ball disk is searched, with lower thresholds.
    """
    rise = on_bgr.astype(np.int16) - off_bgr.astype(np.int16)
    rise = rise - np.median(rise, axis=1, keepdims=True).astype(np.int16)
    h, w = rise.shape[:2]
    yy, xx = np.ogrid[:h, :w]
    disk = (xx - ball_u) ** 2 + (yy - ball_v) ** 2 <= (disk_ratio * ball_r) ** 2
    red = rise[:, :, 2]
    mask = (disk & (red >= min_red_rise) & (red - np.maximum(rise[:, :, 0], rise[:, :, 1]) >= min_red_excess))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    candidates = []
    for component in range(1, count):
        area = int(stats[component, cv2.CC_STAT_AREA])
        if area < min_area_px:
            continue
        ys, xs = np.nonzero(labels == component)
        weights = np.clip(red[ys, xs], 1, None).astype(np.float64)
        candidates.append((int(weights.sum()), area, float(np.average(xs, weights=weights)),
                           float(np.average(ys, weights=weights))))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    if len(candidates) > 1 and candidates[1][0] >= 0.6 * candidates[0][0]:
        return None
    score, area, cx, cy = candidates[0]
    return SpotObservation(Point(cx, cy), area, score)
