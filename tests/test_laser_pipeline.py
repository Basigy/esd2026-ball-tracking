"""Exercise synthetic image spot localization and two-axis correction together."""

import unittest
from math import hypot

import cv2
import numpy as np

from src.sensing.calib import Point, estimate_jacobian, propose_correction
from src.sensing.spot import detect_red_spot


class SyntheticLaserPipelineTest(unittest.TestCase):
    def test_observed_spot_reaches_stationary_ball_center(self):
        target = Point(200, 140)
        off = np.full((240, 320, 3), (50, 60, 70), dtype=np.uint8)
        cv2.circle(off, (200, 140), 24, (55, 180, 205), -1)

        def physical_spot(pan, tilt):
            return Point(160 + 2 * pan + 0.3 * tilt + 14, 120 - 0.2 * pan + 2 * tilt - 8)

        def observe(pan, tilt):
            actual = physical_spot(pan, tilt)
            on = off.copy()
            cv2.circle(on, (round(actual.u), round(actual.v)), 3, (10, 25, 255), -1)
            found = detect_red_spot(off, on, (0, 0, 320, 240))
            self.assertIsNotNone(found)
            return found.point

        step = 8
        j = estimate_jacobian(
            observe(-step, 0), observe(step, 0), observe(0, -step), observe(0, step), step
        )
        pan = tilt = 0
        for _ in range(12):
            measured = observe(pan, tilt)
            if hypot(target.u - measured.u, target.v - measured.v) <= 6:
                break
            dp, dt = propose_correction(target, measured, j, gain=0.65, max_step_ticks=10)
            pan += round(dp)
            tilt += round(dt)
        actual = physical_spot(pan, tilt)
        self.assertLessEqual(hypot(target.u - actual.u, target.v - actual.v), 6)


if __name__ == "__main__":
    unittest.main()
