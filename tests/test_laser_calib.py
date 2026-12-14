"""Check the optical correction direction and refusal of bad observations."""

import unittest

from src.sensing.calib import CalibrationError, Point, estimate_jacobian, propose_correction


class LaserCalibrationTest(unittest.TestCase):
    def test_recovers_coupled_axes_and_reduces_pixel_error(self):
        def spot(pan, tilt):
            return Point(160 + 2 * pan + 0.5 * tilt, 120 - 0.25 * pan + 3 * tilt)

        measured = estimate_jacobian(
            spot(-5, 0), spot(5, 0), spot(0, -5), spot(0, 5), 5
        )
        target = Point(185, 135)
        initial = spot(0, 0)
        pan, tilt = propose_correction(target, initial, measured, gain=1, max_step_ticks=20)
        corrected = spot(pan, tilt)
        self.assertAlmostEqual(corrected.u, target.u)
        self.assertAlmostEqual(corrected.v, target.v)

    def test_missing_spot_refuses_correction(self):
        j = estimate_jacobian(Point(-5, 0), Point(5, 0), Point(0, -5), Point(0, 5), 5)
        with self.assertRaisesRegex(CalibrationError, "No observed spot"):
            propose_correction(Point(10, 10), None, j, gain=0.5, max_step_ticks=5)

    def test_singular_response_is_rejected(self):
        with self.assertRaisesRegex(CalibrationError, "nearly parallel"):
            estimate_jacobian(Point(-5, 0), Point(5, 0), Point(-10, 0), Point(10, 0), 5)

    def test_command_step_is_bounded(self):
        j = estimate_jacobian(Point(-5, 0), Point(5, 0), Point(0, -5), Point(0, 5), 5)
        pan, tilt = propose_correction(
            Point(100, 100), Point(0, 0), j, gain=1, max_step_ticks=4
        )
        self.assertLessEqual(max(abs(pan), abs(tilt)), 4)


if __name__ == "__main__":
    unittest.main()
