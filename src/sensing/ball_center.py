"""Optional tennis-ball color contour center inside a YOLO detection box.

This cheap geometric refinement is exploratory and can fail on other lighting,
occlusion, or similarly colored objects. The YOLO box center remains fallback.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from src.sensing.calib import Point


@dataclass(frozen=True)
class CenterEstimate:
    point: Point
    method: str


def estimate_ball_center(frame: np.ndarray, box: tuple[float, float, float, float] | list[float]) -> CenterEstimate:
    """Use the largest yellow-green contour in a padded YOLO sports-ball ROI."""
    if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8:
        raise ValueError("Expected uint8 BGR frame")
    height, width = frame.shape[:2]
    left, top, right, bottom = box[:4]
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        raise ValueError("Invalid detection box")
    fallback = CenterEstimate(Point((left + right) / 2, (top + bottom) / 2), "yolo_box")
    pad = round(0.1 * max(right - left, bottom - top))
    x1, y1 = max(0, int(left) - pad), max(0, int(top) - pad)
    x2, y2 = min(width, int(right) + pad), min(height, int(bottom) + pad)
    if x2 <= x1 or y2 <= y1:
        return fallback
    hsv = cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (22, 45, 70), (60, 255, 255))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return fallback
    contour = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(contour)
    (cx, cy), radius = cv2.minEnclosingCircle(contour)
    if area <= 50 or radius <= 5 or radius >= max(x2 - x1, y2 - y1):
        return fallback
    point = Point(x1 + cx, y1 + cy)
    if not (left <= point.u <= right and top <= point.v <= bottom):
        return fallback
    return CenterEstimate(point, "yellow_green_contour")
