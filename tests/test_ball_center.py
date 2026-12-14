"""Check color refinement and fallback to the YOLO box center."""

import unittest

import cv2
import numpy as np

from src.sensing.ball_center import estimate_ball_center


class BallCenterTest(unittest.TestCase):
    def test_yellow_ball_center_is_refined(self):
        frame = np.full((180, 320, 3), (60, 65, 70), dtype=np.uint8)
        cv2.circle(frame, (190, 100), 19, (50, 190, 210), -1)
        result = estimate_ball_center(frame, (166, 77, 212, 119))
        self.assertEqual(result.method, "yellow_green_contour")
        self.assertLess(abs(result.point.u - 190), 1)
        self.assertLess(abs(result.point.v - 100), 1)

    def test_color_missing_falls_back_to_detection_box(self):
        frame = np.full((180, 320, 3), (60, 65, 70), dtype=np.uint8)
        result = estimate_ball_center(frame, (160, 80, 200, 120))
        self.assertEqual(result.method, "yolo_box")
        self.assertEqual((result.point.u, result.point.v), (180, 100))


if __name__ == "__main__":
    unittest.main()
