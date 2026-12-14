"""calib_capture loop in the simulated world: pairs, unobserved spots, laser OFF."""

import unittest
from pathlib import Path

from hw.laser import FakeLaser, LaserInterlock
from hw.limits import load_axis_limits
from hw.pca9685 import PCA9685, FakeBus, ServoRig
from src.sensing.calib import fit_affine_pointer
from tests.test_demo_run import INV, TRUE, World
from tools.calib_capture import LASER_AXES, calibrate, full_frame_spot, grid

LIMITS = load_axis_limits(Path(__file__).parent / "fixtures" / "axis-limits-test.json")


def setup(world, block=None):
    laser = FakeLaser()
    interlock = LaserInterlock(laser, clock=lambda: 0.0, throttle_reader=lambda: 0)
    interlock.arm()
    rig = ServoRig(PCA9685(FakeBus(), sleep=lambda s: None), LIMITS, sleep=lambda s: None, warn=lambda m: None)
    rig.home(LASER_AXES)

    def grab():
        visible = block is None or rig.current["laser_pan"] != block
        return world.frame(rig, laser.is_on and visible, visible=False)

    return rig, interlock, laser, grab


class CalibCaptureTest(unittest.TestCase):
    def test_five_points_recover_the_true_mapping(self):
        rig, interlock, laser, grab = setup(World([]))
        # span 8 keeps every simulated spot inside the 320x180 frame (15 would not)
        rows = calibrate(grid(LIMITS, 8), rig, interlock, grab, full_frame_spot, sleep=lambda s: None)
        self.assertEqual([r[4] for r in rows], ["ok"] * 5)
        pointer = fit_affine_pointer([(u, v, p, t) for p, t, u, v, _ in rows], "sim")
        pan, tilt = pointer.to_ticks(*INV(310, 300))
        self.assertAlmostEqual(pan, 310, delta=1.5)
        self.assertAlmostEqual(tilt, 300, delta=1.5)
        self.assertFalse(laser.is_on)

    def test_unobserved_spot_is_recorded_not_invented(self):
        points = grid(LIMITS, 15)
        rig, interlock, laser, grab = setup(World([]), block=points[1][0])
        rows = calibrate(points, rig, interlock, grab, full_frame_spot, sleep=lambda s: None)
        statuses = [r[4] for r in rows]
        self.assertIn("unobserved", statuses)
        self.assertTrue(all(r[2] is None for r in rows if r[4] == "unobserved"))
        self.assertFalse(laser.is_on)

    def test_disarmed_never_turns_on(self):
        rig, interlock, laser, grab = setup(World([]))
        interlock.disarm()
        rows = calibrate(grid(LIMITS, 15), rig, interlock, grab, full_frame_spot, sleep=lambda s: None)
        self.assertTrue(all(r[4].startswith("laser_not_on") for r in rows))
        self.assertNotIn("on", laser.states)

    def test_grid_is_clamped_to_limits(self):
        points = grid(LIMITS, 100)
        self.assertTrue(all(LIMITS["laser_pan"].contains(p) and LIMITS["laser_tilt"].contains(t) for p, t in points))


if __name__ == "__main__":
    unittest.main()
