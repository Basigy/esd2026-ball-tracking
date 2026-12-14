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
