"""Check spot localization and rejection on a tennis-ball-like synthetic scene."""

import unittest

import cv2
import numpy as np

from src.sensing.spot import detect_red_spot


class SpotDetectorTest(unittest.TestCase):
    def setUp(self):
        self.off = np.full((240, 320, 3), (55, 65, 75), dtype=np.uint8)
        cv2.circle(self.off, (170, 130), 24, (60, 185, 210), -1)

    def test_finds_red_spot_on_yellow_ball(self):
        on = self.off.copy()
        cv2.circle(on, (174, 127), 3, (15, 35, 255), -1)
        spot = detect_red_spot(self.off, on, (145, 105, 195, 155))
        self.assertIsNotNone(spot)
        self.assertLess(abs(spot.point.u - 174), 1)
        self.assertLess(abs(spot.point.v - 127), 1)

    def test_bright_nonred_change_does_not_count(self):
        on = self.off.copy()
        cv2.circle(on, (174, 127), 3, (255, 255, 255), -1)
        self.assertIsNone(detect_red_spot(self.off, on, (145, 105, 195, 155)))

    def test_missing_or_ambiguous_spot_is_not_invented(self):
        self.assertIsNone(detect_red_spot(self.off, self.off, (145, 105, 195, 155)))
        on = self.off.copy()
        cv2.circle(on, (160, 130), 3, (15, 35, 255), -1)
        cv2.circle(on, (180, 130), 3, (15, 35, 255), -1)
        self.assertIsNone(detect_red_spot(self.off, on, (145, 105, 195, 155)))


if __name__ == "__main__":
    unittest.main()
