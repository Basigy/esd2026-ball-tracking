"""Check five-pair image calibration without any hardware output."""

import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from src.sensing.calib import CalibrationError
from tools.calibrate_laser_from_images import calibrate_images


class LaserImageCalibrationTest(unittest.TestCase):
    def test_recovers_axis_response_from_off_on_images(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            positions = {
                "center": (0, 0),
                "pan-minus": (-8, 0), "pan-plus": (8, 0),
                "tilt-minus": (0, -8), "tilt-plus": (0, 8),
            }
            for name, (pan, tilt) in positions.items():
                off = np.full((180, 320, 3), 70, dtype=np.uint8)
                on = off.copy()
                u = round(160 + 2 * pan + 0.25 * tilt)
                v = round(90 - 0.25 * pan + 2 * tilt)
                cv2.circle(on, (u, v), 3, (10, 20, 255), -1)
                cv2.imwrite(str(root / f"{name}-off.jpg"), off)
                cv2.imwrite(str(root / f"{name}-on.jpg"), on)
            result = calibrate_images(root, 8, (0, 0, 320, 180))
        j = result["jacobian_px_per_tick"]
        self.assertAlmostEqual(j["du_dpan"], 2, places=1)
        self.assertAlmostEqual(j["dv_dtilt"], 2, places=1)
        self.assertAlmostEqual(j["du_dtilt"], 0.25, places=1)
        self.assertAlmostEqual(j["dv_dpan"], -0.25, places=1)

    def test_missing_pair_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(CalibrationError, "Missing or unreadable"):
                calibrate_images(Path(folder), 8, (0, 0, 320, 180))


if __name__ == "__main__":
    unittest.main()
