"""State machine scenarios L1-L4 with scripted detections (no hardware)."""

import unittest

from src.control.demo_machine import (CONFIRM, DONE, HOME, LOST, MOVE, POINT, SETTLE, WAIT,
                                      DemoMachine, MachineConfig)
from src.control.targets import Ball


class Identity:
    def to_ticks(self, u, v, r=None):
        return (u, v)


def machine(**overrides):
    cfg = MachineConfig(**overrides)
    return DemoMachine(cfg, Identity(), lambda aim: 0 <= aim[0] <= 320 and 0 <= aim[1] <= 240)


class Driver:
    """Feeds frames at 3 fps and performs moves instantly, like the runner."""

    def __init__(self, m):
        self.m, self.t, self.log = m, 0.0, []

    def frame(self, roles):
        self.t += 1 / 3
        cmd = self.m.step(self.t, roles, self.t)
        self.log.append(cmd)
        if cmd.move_to is not None or cmd.go_home:
            self.m.arrived(self.t)
        return cmd

    def run(self, roles, n):
        return [self.frame(roles) for _ in range(n)]


A = Ball(100, 100, 10, 0.9)
B = Ball(220, 100, 10, 0.9)


class L1Test(unittest.TestCase):
    def test_still_ball_confirm_two_then_point_then_home(self):
        d = Driver(machine(dwell_s=2.0))
        cmds = d.run({"A": A}, 15)
        phases = [c.phase for c in cmds]
        self.assertEqual(phases[:2], [CONFIRM, MOVE])
        self.assertIn(POINT, phases)
        self.assertEqual(d.m.phase, DONE)
        # laser never wanted before the OFF reference frame was taken
        first_on = next(i for i, c in enumerate(cmds) if c.laser_wanted)
        self.assertTrue(any(c.take_off_ref for c in cmds[: first_on + 1]))
        self.assertFalse(any(c.laser_wanted for c in cmds if c.phase in (MOVE, SETTLE, CONFIRM, WAIT)))

    def test_one_frame_is_not_enough(self):
        d = Driver(machine())
        d.frame({"A": A})
        d.frame({})
        self.assertEqual(d.m.phase, WAIT)
        self.assertIsNone(d.m.aim)

    def test_outside_workspace_never_moves(self):
        d = Driver(machine())
        far = Ball(400, 100, 10, 0.9)
        cmds = d.run({"A": far}, 6)
        self.assertTrue(all(c.move_to is None for c in cmds))
        self.assertIn("outside_workspace", [c.event for c in cmds])


class L2Test(unittest.TestCase):
    def test_occlusion_turns_off_and_reacquires_with_two_frames(self):
        d = Driver(machine(dwell_s=30))
        d.run({"A": A}, 4)
        self.assertEqual(d.m.phase, POINT)
        lost = d.frame({})
        self.assertEqual(lost.phase, LOST)
        self.assertFalse(lost.laser_wanted)
        d.run({}, 3)
        back = d.run({"A": A}, 4)
        self.assertEqual([c.phase for c in back][:2], [CONFIRM, MOVE])
        self.assertEqual(d.m.phase, POINT)

    def test_long_loss_goes_home(self):
        d = Driver(machine(dwell_s=30, lost_home_s=2.0))
        d.run({"A": A}, 4)
        cmds = d.run({}, 8)
        self.assertTrue(any(c.go_home for c in cmds))
        self.assertEqual(d.m.phase, WAIT)


class L3Test(unittest.TestCase):
    def test_a_then_b_then_home(self):
        d = Driver(machine(sequence=("A", "B"), dwell_s=1.0))
        cmds = d.run({"A": A, "B": B}, 20)
        aims = [c.move_to for c in cmds if c.move_to is not None]
        self.assertEqual(aims[0], (A.u, A.v))
        self.assertEqual(aims[-1], (B.u, B.v))
        self.assertEqual(d.m.phase, DONE)
        switch = [c for c in cmds if c.event == "next_target"]
        self.assertEqual(len(switch), 1)
        self.assertFalse(switch[0].laser_wanted)


class L4Test(unittest.TestCase):
    def test_rolling_ball_is_tracked_with_the_laser_on(self):
        # bonus scenario (student 2026-12-15 03:3x): a slowly rolling ball keeps the laser on it
        d = Driver(machine(dwell_s=30))
        d.run({"A": A}, 4)
        rolling = [d.frame({"A": Ball(110 + 15 * i, 100, 10, 0.9)}) for i in range(6)]
        self.assertTrue(all(c.laser_wanted for c in rolling))
        self.assertTrue(all(c.phase == POINT for c in rolling))
        self.assertIn("track", [c.event for c in rolling])

    def test_fast_jump_still_reconfirms_with_the_laser_off(self):
        d = Driver(machine(dwell_s=30))
        d.run({"A": A}, 4)
        jumps = [d.frame({"A": Ball(110 + 110 * i, 100, 10, 0.9)}) for i in range(1, 4)]   # > track_ratio (10 r)
        self.assertFalse(any(c.laser_wanted for c in jumps))
        self.assertEqual(jumps[0].event, "moved")
        stopped = Ball(200, 100, 10, 0.9)
        d.run({"A": stopped}, 4)
        self.assertEqual(d.m.phase, POINT)
        self.assertEqual(d.m.aim, (200, 100))

    def test_positive_control_loose_tolerance_would_not_reconfirm(self):
        d = Driver(machine(dwell_s=30, moved_tol_ratio=100, confirm_tol_ratio=100))
        d.run({"A": A}, 4)
        cmds = [d.frame({"A": Ball(110 + 15 * i, 100, 10, 0.9)}) for i in range(6)]
        self.assertTrue(any(c.laser_wanted for c in cmds))


if __name__ == "__main__":
    unittest.main()
