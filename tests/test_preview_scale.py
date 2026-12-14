"""Keep the displayed detection box aligned with a larger camera image."""

import unittest

import numpy as np

from src.sensing.stream_observe import box_for_display


class PreviewScaleChecks(unittest.TestCase):
    def test_box_coordinates_follow_display_resolution(self):
        detection = np.zeros((180, 320, 3), dtype=np.uint8)
        display = np.zeros((360, 640, 3), dtype=np.uint8)
        self.assertEqual(
            box_for_display((10, 20, 30, 40, 0.8), detection, display),
            (20, 40, 60, 80, 0.8),
        )

    def test_absent_box_stays_absent(self):
        detection = np.zeros((180, 320, 3), dtype=np.uint8)
        display = np.zeros((360, 640, 3), dtype=np.uint8)
        self.assertIsNone(box_for_display(None, detection, display))
