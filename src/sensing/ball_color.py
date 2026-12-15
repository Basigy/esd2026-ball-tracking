"""Tennis-ball colour check around the YOLO detector.

Rig 2026-12-15 11:4x: the stock YOLO26n 'sports ball' class found a resting ball in 18 of 40 frames
(scores around the 0.25 threshold). The ball's felt is yellow-green (HSV hue 33-37 on the site
frames) while the wall behind the table is yellow (hue 25-26), so the hue separates them.
YOLO stays the primary detector; colour only confirms weak boxes and fills frames YOLO missed.
"""

from __future__ import annotations

import cv2
import numpy as np

HUE = (30, 45)       # OpenCV hue (0-180) of the ball felt; the yellow wall is 25-26
SAT_MIN, VAL_MIN = 110, 100
WEAK_CONF = 0.05     # YOLO boxes down to this score are kept when the colour agrees
COLOR_FRACTION = 0.25
MIN_AREA_PX = 50     # about r >= 4 px
FALLBACK_CONF = 0.2  # score given to colour-only boxes (marked in the log by the detector name)


def tennis_mask(frame: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (HUE[0], SAT_MIN, VAL_MIN), (HUE[1], 255, 255))
    # join the halves split by the white seam
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))


def color_fraction(mask: np.ndarray, box) -> float:
    x1, y1, x2, y2 = (int(round(c)) for c in box[:4])
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    r = max(1.0, 0.35 * min(x2 - x1, y2 - y1))
    y0, y1_ = max(0, int(cy - r)), min(mask.shape[0], int(cy + r) + 1)
    x0, x1_ = max(0, int(cx - r)), min(mask.shape[1], int(cx + r) + 1)
    inner = mask[y0:y1_, x0:x1_]
    return float((inner > 0).mean()) if inner.size else 0.0


def color_boxes(mask: np.ndarray):
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    boxes = []
    for i in range(1, n):
        x, y, w, h, area = (int(s) for s in stats[i])
        if area < MIN_AREA_PX or not 0.6 <= w / max(h, 1) <= 1.7:
            continue
        fill = area / (np.pi * (max(w, h) / 2) ** 2)
        if fill < 0.5:
            continue
        boxes.append([float(x), float(y), float(x + w), float(y + h), FALLBACK_CONF, area])
    boxes.sort(key=lambda b: -b[5])
    return [b[:5] for b in boxes]


class ColorCheckedDetector:
    """detect_all(frame) like the YOLO detector's: [x1, y1, x2, y2, score] boxes."""

    def __init__(self, yolo, strong: float):
        self.yolo, self.strong = yolo, strong
        yolo.confidence = min(strong, WEAK_CONF)
        self.last_source = ""

    def __call__(self, frame):
        return self.detect_all(frame)

    @property
    def persons(self):
        return getattr(self.yolo, "persons", [])

    def detect_all(self, frame):
        mask = tennis_mask(frame)
        boxes = [b for b in self.yolo.detect_all(frame)
                 if b[4] >= self.strong or color_fraction(mask, b) >= COLOR_FRACTION]
        if boxes:
            self.last_source = "yolo"
            return boxes
        boxes = color_boxes(mask)
        self.last_source = "color" if boxes else ""
        return boxes
