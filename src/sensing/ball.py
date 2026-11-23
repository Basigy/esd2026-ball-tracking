"""Find yellow-green ball candidates in OpenCV BGR images."""

from dataclasses import dataclass
from math import pi

import cv2
import numpy as np


@dataclass(frozen=True)
class Ball:
    u_px: float
    v_px: float
    radius_px: float
    circularity: float


@dataclass(frozen=True)
class HsvConfig:
    lower: tuple[int, int, int] = (20, 85, 70)
    upper: tuple[int, int, int] = (45, 255, 255)
    min_area_fraction: float = 0.001
    max_area_fraction: float = 0.15
    min_circularity: float = 0.75

    def __post_init__(self):
        limits = (179, 255, 255)
        if len(self.lower) != 3 or len(self.upper) != 3 or any(
            not 0 <= low <= high <= limit
            for low, high, limit in zip(self.lower, self.upper, limits)
        ):
            raise ValueError("HSV bounds must be ordered and within H=0..179, S/V=0..255")


class HsvBallDetector:
    """Return the largest current-frame candidate, or None on loss."""

    def __init__(self, config: HsvConfig):
        self.config = config
        self.lower = np.asarray(config.lower, dtype=np.uint8)
        self.upper = np.asarray(config.upper, dtype=np.uint8)
        self.kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))

    def detect(self, frame: np.ndarray) -> Ball | None:
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, self.lower, self.upper)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self.kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        height, width = frame.shape[:2]
        min_area = height * width * self.config.min_area_fraction
        max_area = height * width * self.config.max_area_fraction
        best_area = 0.0
        best_ball = None
        for contour in contours:
            area = cv2.contourArea(contour)
            if not min_area <= area <= max_area or area <= best_area:
                continue
            perimeter = cv2.arcLength(contour, True)
            if perimeter == 0:
                continue
            circularity = 4 * pi * area / (perimeter * perimeter)
            if circularity < self.config.min_circularity:
                continue
            (u, v), radius = cv2.minEnclosingCircle(contour)
            best_ball = Ball(u, v, radius, circularity)
            best_area = area
        return best_ball
