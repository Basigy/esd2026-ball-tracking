"""lock_exposure freezes AE/AWB at the settled values (fake camera)."""

import unittest

from src.sensing.observe import lock_exposure


class FakeCamera:
    def __init__(self):
        self.controls = None

    def capture_metadata(self):
        return {"ExposureTime": 16000, "AnalogueGain": 2.5, "ColourGains": (1.8, 1.6), "Lux": 120}

    def set_controls(self, controls):
        self.controls = controls


class LockExposureTest(unittest.TestCase):
    def test_freezes_auto_exposure_and_white_balance_at_measured_values(self):
        cam = FakeCamera()
        applied = lock_exposure(cam, sleep=lambda s: None)
        self.assertEqual(cam.controls, applied)
        self.assertFalse(applied["AeEnable"])
        self.assertFalse(applied["AwbEnable"])
        self.assertEqual(applied["ExposureTime"], 16000)
        self.assertEqual(applied["ColourGains"], (1.8, 1.6))
        self.assertNotIn("Lux", applied)


if __name__ == "__main__":
    unittest.main()
