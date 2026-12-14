"""auto_aim in a simulated world: off-screen start, binding tilt, positive controls."""

import unittest
from math import hypot
from pathlib import Path

import numpy as np

from hw.laser import FakeLaser, LaserInterlock
from hw.limits import load_axis_limits
from hw.pca9685 import PCA9685, FakeBus, ServoRig
from src.control.targets import Ball
from tools.auto_aim import Aimer, AimError, run
from tools.calib_capture import full_frame_spot

LIMITS = load_axis_limits(Path(__file__).parent / "fixtures" / "axis-limits-test.json")
TO_PIXEL = lambda p, t: ((330 - p) / 0.2, (t - 290) / 0.15)  # noqa: E731
# Measured on the rig 2026-12-15 01:09: pan about -1.7 px/tick, tilt only about 0.25 px/tick
WEAK_TILT = lambda p, t: (160 - 1.7 * (p - 300), 100 + 0.25 * (t - 300))  # noqa: E731


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class StickyRig(ServoRig):
    """Tilt moves only when pushed by more than 6 ticks and stops 3 ticks short."""

    def __init__(self, *a, sticky=True, frozen=False, **k):
        super().__init__(*a, **k)
        self.actual, self.sticky, self.frozen = {}, sticky, frozen

    def _ramp(self, goal):
        result = super()._ramp(goal)
        for axis in goal:
            cmd = self.current[axis]
            act = self.actual.get(axis, cmd)
            if axis == "laser_tilt" and self.frozen:
                pass
            elif axis == "laser_tilt" and self.sticky:
                delta = cmd - act
                if abs(delta) > 6:
                    act = cmd - (3 if delta > 0 else -3)
            else:
                act = cmd
            self.actual[axis] = act
        return result


class World:
    def __init__(self, ball=(150, 100), bias=(0.0, 0.0), r=12, hidden=None):
        self.ball, self.bias, self.r = ball, bias, r
        self.hidden = hidden  # callable(u, v) -> True where the spot is occluded

    to_pixel = staticmethod(TO_PIXEL)

    def frame(self, rig, laser_on):
        img = np.full((180, 320, 3), 40, np.uint8)
        yy, xx = np.ogrid[:180, :320]
        img[(xx - self.ball[0]) ** 2 + (yy - self.ball[1]) ** 2 <= self.r ** 2] = (60, 200, 200)
        if laser_on:
            pan, tilt = rig.actual["laser_pan"], rig.actual["laser_tilt"]
            u, v = self.to_pixel(pan, tilt)
            u, v = int(round(u + self.bias[0])), int(round(v + self.bias[1]))
            if self.hidden is not None and self.hidden(u, v):
                return img
            if 1 <= u < 319 and 1 <= v < 179:
                img[v - 1:v + 2, u - 1:u + 2] = (40, 40, 255)
        return img


def setup(world, limits=LIMITS, **rig_kw):
    clock = Clock()
    laser = FakeLaser()
    interlock = LaserInterlock(laser, clock=clock, throttle_reader=lambda: 0)
    interlock.arm()
    rig = StickyRig(PCA9685(FakeBus(), sleep=lambda s: None), limits, sleep=lambda s: None,
                    warn=lambda m: None, **rig_kw)
    rig.home(("laser_pan", "laser_tilt"))
    rig.actual.update(rig.current)
    aimer = Aimer(rig, interlock, lambda: world.frame(rig, laser.is_on), full_frame_spot,
                  sleep=clock.sleep, clock=clock, log=lambda m: None)
    ball = Ball(world.ball[0], world.ball[1], world.r, 0.9)
    return aimer, ball, laser


class AutoAimTest(unittest.TestCase):
    def test_finds_off_screen_spot_and_converges_with_binding_tilt(self):
        world = World(bias=(0, 80))  # spot at home lands below the frame (on the "floor")
        aimer, ball, laser = setup(world)
        self.assertIsNone(aimer.pulse("precheck"))  # premise: invisible at home
        aimer.pairs.clear()
        spot, err, jac, pointer = run(aimer, ball, LIMITS, "sim", pan_span=60, tilt_up=90, goal_ratio=0.3)
        self.assertLessEqual(err, 0.5 * ball.r)
        self.assertFalse(laser.is_on)
        self.assertGreaterEqual(len(aimer.pairs), 5)
        pan, tilt = pointer.to_ticks(ball.u, ball.v)
        self.assertLess(hypot(pan - aimer.pos[0], tilt - aimer.pos[1]), 6)

    def test_weak_tilt_response_measured_on_the_rig_still_converges(self):
        from dataclasses import replace
        rig_limits = {**LIMITS, "laser_tilt": replace(LIMITS["laser_tilt"], min_tick=200, max_tick=420)}  # rig-like width
        world = World(ball=(160, 104))
        world.to_pixel = WEAK_TILT
        aimer, ball, _ = setup(world, rig_limits, sticky=False)
        _, err, jac, _ = run(aimer, ball, rig_limits, "sim", 60, 90, 0.3)
        self.assertAlmostEqual(jac.dv_dtilt, 0.25, delta=0.05)
        self.assertLessEqual(err, 0.3 * ball.r)

    def test_ball_detection_retries_and_saves_the_frame_on_failure(self):
        from tools.auto_aim import median_ball
        seen = iter([[], [], [(10, 10, 30, 30, 0.9)], [], [(12, 10, 32, 30, 0.8)], [(11, 10, 31, 30, 0.9)]])
        ball = median_ball(lambda f: next(seen), lambda: "frame")
        self.assertAlmostEqual(ball.u, 21)
        saved = []
        with self.assertRaises(AimError):
            median_ball(lambda f: [], lambda: "frame", save=saved.append)
        self.assertEqual(saved, ["frame"])

    def test_hidden_spot_backs_off_halfway_toward_the_last_visible_aim(self):
        # Rig 2026-12-15 02:13: after a big step the spot vanished near the ball (parallax).
        from src.sensing.calib import Jacobian, Point

        aimer, ball, _ = setup(World(), sticky=False)
        start = aimer.pos
        script = iter([None, None, Point(ball.u, ball.v)])  # converge miss, retry miss, back-off hit
        aimer.pulse = lambda phase: next(script)
        moves = []
        original = aimer.go
        aimer.go = lambda pan, tilt, approach=None: (moves.append((pan, tilt)), original(pan, tilt))[1]
        jac = Jacobian(-5.0, 0.0, 0.0, 6.7)
        spot, err = aimer.converge(ball, jac, Point(ball.u + 60, ball.v))
        self.assertEqual(err, 0)
        corrected = moves[0]
        self.assertEqual(moves[1], corrected)  # first miss: same aim from farther away
        self.assertEqual(moves[2], (round((corrected[0] + start[0]) / 2), round((corrected[1] + start[1]) / 2)))

    def test_converges_without_binding(self):
        aimer, ball, _ = setup(World(), sticky=False)
        _, err, _, _ = run(aimer, ball, LIMITS, "sim", 60, 90, 0.3)
        self.assertLessEqual(err, 0.3 * ball.r)

    def test_laser_never_on_while_moving(self):
        world = World(bias=(0, 80))
        aimer, ball, laser = setup(world)
        original = aimer.rig._ramp

        def guarded(goal):
            self.assertFalse(laser.is_on, "servo moved with the laser ON")
            return original(goal)

        aimer.rig._ramp = guarded
        run(aimer, ball, LIMITS, "sim", 60, 90, 0.3)

    def test_on_budget_cooldown_is_waited_out(self):
        aimer, ball, laser = setup(World(bias=(0, 80)))
        aimer.on_s = 1.2
        _, err, _, _ = run(aimer, ball, LIMITS, "sim", 60, 90, 0.3)
        self.assertGreater(aimer.pulses * aimer.on_s, 5.0)  # needed more ON time than one budget
        self.assertLessEqual(err, 0.5 * ball.r)

    def test_positive_control_frozen_tilt_is_reported(self):
        aimer, ball, _ = setup(World(ball=(150, 40)), frozen=True)
        with self.assertRaises(AimError):
            spot, err, _, _ = run(aimer, ball, LIMITS, "sim", 60, 90, 0.3)
            if err > 0.5 * ball.r:
                raise AimError("not converged")

    def test_ball_beyond_laser_reach_fails_without_a_pointer(self):
        # Rig 2026-12-15 02:05: laser pan stuck at its 297 limit, yet "AIMED" was printed.
        aimer, ball, laser = setup(World(ball=(300, 100), bias=(-100, 0)), sticky=False)  # needs pan 250 < min 260
        with self.assertRaises(AimError) as ctx:
            run(aimer, ball, LIMITS, "sim", 60, 90, 0.3)
        self.assertRegex(str(ctx.exception), "reach|converge")
        self.assertFalse(laser.is_on)

    def test_under_voltage_during_a_pulse_is_waited_out(self):
        world = World()
        aimer, ball, laser = setup(world, sticky=False)
        state = {"n": 0}

        def flaky():
            state["n"] += 1
            return 0x50005 if 3 <= state["n"] <= 5 else 0x50000

        aimer.interlock.read_throttled = flaky
        _, err, _, _ = run(aimer, ball, LIMITS, "sim", 60, 90, 0.3)
        self.assertLessEqual(err, 0.3 * ball.r)
        self.assertGreaterEqual(state["n"], 5)  # premise: the flag was actually seen

    def test_spot_never_visible_raises_and_laser_off(self):
        aimer, ball, laser = setup(World(bias=(0, 500)))
        with self.assertRaises(AimError):
            run(aimer, ball, LIMITS, "sim", 20, 20, 0.3)
        self.assertFalse(laser.is_on)


if __name__ == "__main__":
    unittest.main()
