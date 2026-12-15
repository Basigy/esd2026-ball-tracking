"""Demo scenarios (student 2026-12-15 03:3x) end to end in a rig-like simulated world.

The world models what made the real laser miss on 2026-12-15:
  * parallax: the laser ticks for a pixel depend on the ball distance (radius r);
  * a binding laser tilt: it moves only TILT_GAIN of the commanded change and
    ignores changes under TILT_DEADBAND ticks;
  * the red spot is invisible while it sits on the yellow ball (< 0.5 r);
  * a camera tower that turns (search poses) with the real tick numbers.
The system only knows a pointer calibrated at one depth at the center pose, like
tools.auto_aim. Each scenario is judged by the TRUE laser error from the world
(not by what the camera saw), so a hidden spot cannot pass as a hit.
"""

import csv
import io
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from hw.laser import FakeLaser, LaserInterlock
from hw.limits import load_axis_limits
from hw.pca9685 import PCA9685, FakeBus, ServoRig
from src.control.demo_machine import DemoMachine, MachineConfig
from src.control.demo_run import FIELDS, LASER_AXES, Learner, Pose, Runner, Search, derive_pose_pointer
from src.sensing.calib import AffinePointer, fit_affine_pointer
from tools.check_demo_log import check

LIMITS = load_axis_limits(Path(__file__).parent.parent / "configs" / "axis-limits.json")
HEAD = {"center": 462, "left": 532, "right": 392}
KH = 1.8                    # image px per camera pan tick (+ = left turn -> scene moves right)
PAN0, TILT0 = 384.0, 380.0  # laser ticks that hit (160, 90) at radius R0
KP, KT = 0.55, 0.6          # laser ticks per px (pan: + = left, tilt: + = down)
PAR_P, PAR_T = 0.8, 1.0     # parallax ticks per px of radius
R0 = 15.0
TILT_GAIN, TILT_DEADBAND = 0.75, 2.0
FRAME_S = 0.43              # Pi 3 frame period (2.3 fps)


def true_ticks(U, V, r):
    """Laser ticks that put the spot on center-camera pixel (U, V) at the depth of radius r."""
    return PAN0 - KP * (U - 160) + PAR_P * (r - R0), TILT0 + KT * (V - 90) + PAR_T * (r - R0)


class RigWorld:
    def __init__(self, balls):
        self.balls = [list(b) for b in balls]   # [U, V, r] in center-camera pixels
        self.hidden = False
        self.occluders = []   # (u0, u1, v0, v1) image boxes (e.g. furniture) the spot is hidden behind
        self.actual_tilt = None
        self._tilt_cmd = None

    def head_shift(self, rig):
        return (rig.current.get("head_pan", HEAD["center"]) - HEAD["center"]) * KH

    def visible_balls(self, rig):
        if self.hidden:
            return []
        shift = self.head_shift(rig)
        return [(U + shift, V, r) for U, V, r in self.balls if -r < U + shift < 320 + r]

    def tilt(self, rig):
        cmd = rig.current["laser_tilt"]
        if self.actual_tilt is None:
            self.actual_tilt, self._tilt_cmd = float(cmd), float(cmd)
        elif abs(cmd - self._tilt_cmd) >= TILT_DEADBAND:
            self.actual_tilt += TILT_GAIN * (cmd - self._tilt_cmd)
            self._tilt_cmd = float(cmd)
        return self.actual_tilt

    def spot(self, rig, ball):
        """Spot pixel in the current camera view, the laser hitting at the depth of `ball`."""
        U, V, r = ball
        pan, tilt = rig.current["laser_pan"], self.tilt(rig)
        su = 160 - (pan - PAN0 - PAR_P * (r - R0)) / KP + self.head_shift(rig)
        sv = 90 + (tilt - TILT0 - PAR_T * (r - R0)) / KT
        return su, sv

    def true_error(self, rig, index):
        """Distance (in radii) between the laser's hit point and ball `index`, from the world."""
        U, V, r = self.balls[index]
        su, sv = self.spot(rig, (U, V, r))
        return math.hypot(su - (U + self.head_shift(rig)), sv - V) / r

    def frame(self, rig, laser_on):
        img = np.full((180, 320, 3), 40, np.uint8)
        yy, xx = np.ogrid[:180, :320]
        seen = self.visible_balls(rig)
        for u, v, r in seen:
            img[(xx - u) ** 2 + (yy - v) ** 2 <= r * r] = (60, 200, 200)
        if laser_on and self.balls:
            pan, tilt = rig.current["laser_pan"], rig.current["laser_tilt"]
            near = min(self.balls, key=lambda b: math.hypot(true_ticks(*b)[0] - pan, true_ticks(*b)[1] - tilt))
            su, sv = self.spot(rig, near)
            on_ball = any(math.hypot(su - u, sv - v) < 0.5 * r for u, v, r in seen)
            behind = any(u0 <= su <= u1 and v0 <= sv <= v1 for u0, u1, v0, v1 in self.occluders)
            if not on_ball and not behind and 1 <= su < 319 and 1 <= sv < 179:
                img[int(sv) - 1:int(sv) + 2, int(su) - 1:int(su) + 2] = (40, 40, 255)
            elif on_ball and VISIBLE_ON_BALL:
                # faint dot on the felt (rig 2026-12-15 11:3x: red rise 30-43)
                ys, xs = slice(int(sv) - 1, int(sv) + 2), slice(int(su) - 1, int(su) + 2)
                patch = img[ys, xs].astype(int)
                patch[..., 2] = np.minimum(255, patch[..., 2] + 40)
                img[ys, xs] = patch.astype(np.uint8)
        return img

    def detect(self, rig):
        return [[u - r, v - r, u + r, v + r, 0.9] for u, v, r in self.visible_balls(rig)]


def center_pointer():
    """auto_aim at the center pose with the ball at radius R0 (spots on the floor near the ball)."""
    pairs = [(u, v, *true_ticks(u, v, R0)) for u, v in [(160, 90), (90, 50), (230, 50), (90, 130), (230, 130)]]
    return fit_affine_pointer(pairs, "center")


class Session:
    """One rig session; several runs share the learners (configs/learned-*.json) like on the Pi."""

    def __init__(self, learn=True):
        base = center_pointer()
        self.learners = {"center": Learner(base, R0) if learn else None}
        self.base = base

    def poses(self, names):
        first = Pose("center", {"head_pan": HEAD["center"], "head_tilt": 160}, self.base, None,
                     self.learners["center"])
        if first.learner:
            first.pointer = first.learner.pointer
        out = [first]
        for name in names[1:]:
            data = derive_pose_pointer(first, name, HEAD[name])
            base = AffinePointer.from_json(data)
            if name not in self.learners and self.learners["center"] is not None:
                d = data["pan"][2] - self.base.pan[2]
                seed = [(u, v, r, p + d, t) for u, v, r, p, t in self.learners["center"].pointer.samples]
                self.learners[name] = Learner(base, R0, None, seed)
            learner = self.learners.get(name)
            out.append(Pose(name, data["head"], learner.pointer if learner else base, None, learner))
        return out

    def run(self, balls, sequence=("A",), seconds=30.0, hide=None, search=(), train=False, dwell=6.0,
            roll=None, refine_max=8, occluders=(), person=False, roll_window=None, cfg=None):
        world = RigWorld(balls)
        self.capture = []
        world.occluders = list(occluders)
        clock = [0.0]
        now = lambda: clock[0]  # noqa: E731
        laser = FakeLaser()
        interlock = LaserInterlock(laser, clock=now, throttle_reader=lambda: 0)
        interlock.arm()
        rig = ServoRig(PCA9685(FakeBus(), sleep=lambda s: None), LIMITS, sleep=lambda s: None, warn=lambda m: None)
        rig.home()
        names = ["center", *search] if search else ["center"]
        poses = self.poses(names)
        rig.move(dict(poses[0].head))
        machine = DemoMachine(MachineConfig(sequence=sequence, dwell_s=dwell, refine_max=refine_max, train=train,
                                            **(cfg or {})),
                              poses[0].pointer, lambda a: False)
        stream = io.StringIO()
        writer = csv.DictWriter(stream, FIELDS)
        writer.writeheader()
        class Detect:
            persons = [[130.0, 20.0, 170.0, 80.0, 0.9]] if person else []   # behind the ball

            def __call__(self, img):
                return world.detect(rig)

        runner = Runner(detect=Detect(), rig=rig, interlock=interlock, machine=machine,
                        limits=LIMITS, writer=writer, clock=now, log=lambda m: None,
                        search=Search(poses, look_s=1.5, settle_s=0.6) if search else None,
                        learner=poses[0].learner, train=train)
        runner.person_guard = person
        machine.in_workspace = runner.in_workspace
        machine.clamp = runner.clamp_aim
        trace = []   # (t, phase, role, laser_on, true error of the role's ball)
        while clock[0] < seconds and machine.phase != "done":
            clock[0] += FRAME_S
            world.hidden = bool(hide and hide[0] <= clock[0] < hide[1])
            if roll and (roll_window is None or roll_window[0] <= clock[0] < roll_window[1]):
                world.balls[0][0] += roll * FRAME_S
            # true error when the frame is taken (what the camera sees: the laser placed last frame)
            idx = runner_index(runner, world, rig, machine.role, sequence)
            self.capture.append((clock[0], laser.is_on, world.true_error(rig, idx) if idx is not None else None))
            runner.process(world.frame(rig, laser.is_on), clock[0])
            interlock.watchdog()
            role = machine.role
            index = runner_index(runner, world, rig, role, sequence)
            err = world.true_error(rig, index) if index is not None else None
            trace.append((clock[0], machine.phase, role, laser.is_on, err))
        path = Path(tempfile.mkdtemp()) / "demo.csv"
        path.write_text(stream.getvalue(), encoding="utf-8")
        return path, trace, machine, list(csv.DictReader(io.StringIO(stream.getvalue())))


def runner_index(runner, world, rig, role, sequence):
    """Which world ball the current role is (nearest to the machine's aimed ball)."""
    ball = runner.machine.aimed_ball
    if ball is None:
        return None
    shift = world.head_shift(rig)
    return min(range(len(world.balls)), key=lambda i: math.hypot(world.balls[i][0] + shift - ball.u,
                                                                 world.balls[i][1] - ball.v))


VISIBLE_ON_BALL = False   # True: the dot on the ball is seen faintly (detect_spot_on_ball)


def hit_windows(trace, tol=0.3):
    """Per role: the first time the laser was ON with a true error <= tol, and the hold after it."""
    out = {}
    for t, phase, role, on, err in trace:
        if on and err is not None and phase == "point":
            entry = out.setdefault(role, {"first_on": t, "hit_at": None, "on_frames": 0, "on_hits": 0})
            entry["on_frames"] += 1
            if err <= tol:
                entry["on_hits"] += 1
                if entry["hit_at"] is None:
                    entry["hit_at"] = t
    return out


class ScenarioTest(unittest.TestCase):
    def assert_hit(self, trace, role="A", within_s=6.0, hold=0.7):
        # hit = true error <= 0.5 r (criterion approved by the student 2026-12-14 22:44)
        w = hit_windows(trace, tol=0.5)[role]
        self.assertIsNotNone(w["hit_at"], f"{role}: never within 0.5 r")
        self.assertLessEqual(w["hit_at"] - w["first_on"], within_s, f"{role}: slow to hit")
        self.assertGreaterEqual(w["on_hits"] / w["on_frames"], hold, f"{role}: did not hold the hit")

    def test_1_l1_l2_position_1(self):
        s = Session()
        path, trace, _, rows = s.run([(130, 100, 16)], hide=(9.0, 11.0), seconds=22, dwell=8.0)
        self.assertEqual(check(path)[0], [])
        before = [x for x in trace if x[0] < 9.0]
        after = [x for x in trace if x[0] > 11.0]
        self.assert_hit(before)
        self.assertTrue(all(not on for t, _, _, on, _ in trace if 9.0 <= t < 11.0))   # occluded -> OFF
        self.assert_hit(after, within_s=4.0)   # re-acquired and on the ball again

    def test_2_l1_l2_position_2_near_ball(self):
        s = Session()
        path, trace, _, _ = s.run([(205, 125, 21)], hide=(9.0, 11.0), seconds=22, dwell=8.0)
        self.assertEqual(check(path)[0], [])
        self.assert_hit([x for x in trace if x[0] < 9.0])
        self.assert_hit([x for x in trace if x[0] > 11.0], within_s=4.0)

    def test_3_off_screen_ball_found_by_camera_search(self):
        s = Session()
        path, trace, _, rows = s.run([(-30, 95, 15)], search=("left", "right"), hide=(14.0, 16.0),
                                     seconds=30, dwell=10.0)
        self.assertEqual(check(path)[0], [])
        self.assertIn("search:left", " ".join(r["event"] for r in rows))
        self.assert_hit([x for x in trace if x[0] < 14.0], within_s=7.0)
        self.assert_hit([x for x in trace if x[0] > 16.0], within_s=4.0)

    def test_3b_off_screen_beyond_laser_reach_stays_inside_the_limits(self):
        # the laser tower reaches less far to the right than the camera sees (pan limit 292)
        s = Session()
        _, trace, _, rows = s.run([(380, 100, 15)], search=("left", "right"), seconds=12, dwell=6.0)
        self.assertIn("search:right", " ".join(r["event"] for r in rows))
        pans = [float(r["pan_tick"]) for r in rows if r["pan_tick"]]
        self.assertGreaterEqual(min(pans), LIMITS["laser_pan"].min_tick)

    def test_4_l3_two_balls_position_1(self):
        s = Session()
        path, trace, machine, _ = s.run([(90, 100, 15), (230, 110, 15)], sequence=("A", "B"), seconds=30, dwell=4.0)
        self.assertEqual(check(path)[0], [])
        self.assert_hit(trace, "A")
        self.assert_hit(trace, "B")
        self.assertEqual(machine.phase, "done")

    def test_5_l3_two_balls_position_2(self):
        s = Session()
        _, trace, machine, _ = s.run([(70, 130, 19), (250, 80, 13)], sequence=("A", "B"), seconds=30, dwell=4.0)
        self.assert_hit(trace, "A")
        self.assert_hit(trace, "B")
        self.assertEqual(machine.phase, "done")

    def test_6_l3_one_in_view_one_outside(self):
        s = Session()
        _, trace, machine, rows = s.run([(140, 100, 15), (-30, 95, 15)], sequence=("A", "B"),
                                        search=("left", "right"), seconds=40, dwell=4.0)
        self.assertIn("search:left", " ".join(r["event"] for r in rows))
        self.assert_hit(trace, "A")
        self.assert_hit(trace, "B", within_s=7.0)
        self.assertEqual(machine.phase, "done")

    def test_6b_l3_done_ball_seen_again_from_the_left_pose_is_skipped(self):
        # rig 2026-12-15 13:0x: A done at center (123, 96) reappeared at left (261, 90) and was taken as B
        s = Session()
        _, trace, machine, rows = s.run([(120, 100, 15), (-40, 95, 15)], sequence=("A", "B"),
                                        search=("left", "right"), seconds=45, dwell=4.0)
        self.assert_hit(trace, "A")
        self.assert_hit(trace, "B", within_s=8.0)
        b_rows = [r for r in rows if r.get("role") == "B" and r["u_px"] and r.get("pose") == "left"]
        self.assertTrue(b_rows)
        self.assertLess(float(b_rows[-1]["u_px"]), 200)   # the left-hand ball, not A at ~245

    def test_positive_control_without_corrections_the_same_world_misses(self):
        s = Session(learn=False)
        _, trace, _, _ = s.run([(70, 130, 19), (250, 80, 13)], sequence=("A", "B"), seconds=30, dwell=4.0,
                               refine_max=0)
        with self.assertRaises(AssertionError):
            self.assert_hit(trace, "B")

    def test_9_ball_next_to_an_object(self):
        # student 2026-12-15 10:2x: a ball right next to furniture must work too. The box hides the
        # spot on the ball's frame-center side, where the first peek goes.
        import src.control.demo_run as D
        box = (131, 200, 60, 140)
        D.PEEK_ENABLED[0] = True   # opt-in since 14:4x
        try:
            _, trace, _, rows = Session().run([(125, 100, 16)], seconds=14, dwell=10.0, occluders=[box])
        finally:
            D.PEEK_ENABLED[0] = False
        self.assertIn("peek2", " ".join(r["event"] for r in rows))
        self.assert_hit(trace, within_s=5.0)

    def test_9_positive_control_one_peek_direction_is_not_enough(self):
        import src.control.demo_run as D
        saved = D.PEEK_DIRS
        D.PEEK_DIRS = saved[:1]
        D.PEEK_ENABLED[0] = True
        try:
            _, trace, _, rows = Session().run([(125, 100, 16)], seconds=14, dwell=10.0,
                                              occluders=[(131, 200, 60, 140)])
        finally:
            D.PEEK_DIRS = saved
            D.PEEK_ENABLED[0] = False
        # one direction never brings the spot into view (since 14:4x the laser then returns to the first
        # aim instead of hunting, so the hit itself is not the discriminating signal)
        self.assertTrue(all(r["spot_found"] == "0" for r in rows if r["spot_measured"] == "1"))

    def test_7_bonus_rolling_ball_is_followed(self):
        world_trace = Session().run([(100, 110, 16)], seconds=22, dwell=30.0, roll=8.0)[1]   # 8 px/s
        late = [x for x in world_trace if x[0] > 8.0 and x[3]]
        self.assertTrue(late, "laser not on while rolling")
        self.assertLess(np.median([x[4] for x in late]), 0.5)

    def _roll(self, px_per_frame, frames=6, cfg=None):
        """Hit a still ball, then roll it right at px_per_frame for `frames` frames (student 13:2x: follow it).

        Judged by the true error when each frame is taken (the laser was placed on the previous frame)."""
        t0 = 5.0   # within the 10 s ON budget of the first hit
        s = Session()
        _, trace, machine, rows = s.run([(100, 110, 16)], seconds=14, dwell=30.0, roll=px_per_frame / FRAME_S,
                                        roll_window=(t0, t0 + frames * FRAME_S), cfg=cfg)
        rolling = [x for x in s.capture if t0 + 1.5 * FRAME_S < x[0] < t0 + (frames + 0.5) * FRAME_S]
        return trace, rolling, rows

    def test_7b_roll_is_followed_with_the_laser_on(self):
        # 15 ticks/frame (student cap) is about 27 px/frame here (0.55 tick/px) incl. the one-frame lead
        for r_per_frame in (0.3, 0.5, 1.0):
            trace, rolling, rows = self._roll(16 * r_per_frame)
            with self.subTest(r_per_frame=r_per_frame):
                self.assertTrue(rolling and all(on for _, on, _ in rolling), "laser went OFF while rolling")
                errs = [e for *_, e in rolling]
                self.assertLess(np.median(errs), 0.5, errs)
                pans = [float(r["pan_tick"]) for r in rows if r["event"] == "track"]
                self.assertGreater(max(pans) - min(pans), 5)    # premise: the laser really moved
                self.assertTrue(any(r["event"] == "track_settle" for r in rows))
                self.assert_hit([x for x in trace if x[0] > 5.0 + 8 * FRAME_S])   # on the stopped ball again

    def test_7c_too_fast_roll_lags_then_hits_where_it_stops(self):
        trace, rolling, rows = self._roll(16 * 3.0, frames=3)
        self.assertGreater(np.median([e for *_, e in rolling]), 0.5)          # cap: cannot keep up at 3 r/frame
        self.assert_hit([x for x in trace if x[0] > 5.0 + 6 * FRAME_S])

    def test_7d_positive_control_a_laser_that_does_not_follow_fails(self):
        _, rolling, _ = self._roll(16 * 1.0, cfg={"track_max_ticks": 0.0})
        self.assertGreater(np.median([e for *_, e in rolling]), 0.5)

    def test_8_train_then_first_shot_at_new_places(self):
        trained, plain = Session(), Session(learn=False)
        trained.run([(120, 90, 14)], train=True, seconds=10, dwell=1.0)
        trained.run([(200, 120, 20)], train=True, seconds=10, dwell=1.0)
        trained.run([(160, 70, 12)], train=True, seconds=10, dwell=1.0)
        firsts = {}
        for name, session in (("trained", trained), ("plain", plain)):
            _, trace, _, _ = session.run([(200, 130, 24)], seconds=4, dwell=3.0, refine_max=0)
            firsts[name] = next(err for _, phase, _, on, err in trace if on and err is not None)   # true error
        self.assertGreater(firsts["plain"], 0.5)                 # premise: untrained first shot misses
        self.assertLess(firsts["trained"], 0.5 * firsts["plain"])


if __name__ == "__main__":
    unittest.main()


# ---- floor grid sweep (tools.grid_sweep) -------------------------------------------------------
def r_floor(v):
    """Ball radius [px] of a ball whose floor contact is at image row v (lower = closer = bigger)."""
    return 2.0 + 0.15 * v


def floor_ball(U, V):
    """A ball resting on the floor with its center at (U, V): r = r_floor(V + r)."""
    return (U, V, (2.0 + 0.15 * V) / 0.85)


def floor_spot(pan, tilt):
    V = (tilt - TILT0 + 90 * KT - PAR_T * (2.0 - R0)) / (KT + 0.15 * PAR_T)
    r = r_floor(V)
    return 160 - (pan - PAN0 - PAR_P * (r - R0)) / KP, V


class FakeAimer:
    def __init__(self):
        self.pos = (PAN0, TILT0)
        self.pulses = 0

    def go(self, pan, tilt, approach=None):
        self.pos = (pan, tilt)

    def pulse(self, phase):
        from src.sensing.calib import Point
        self.pulses += 1
        u, v = floor_spot(*self.pos)
        return Point(u, v) if 0 <= u < 320 and 0 <= v < 180 else None


def floor_base():
    from src.sensing.calib import fit_floor_pointer
    from tools.grid_sweep import make_grid, sweep

    grid = make_grid(center_pointer(), LIMITS)
    pairs = sweep(FakeAimer(), grid, log=lambda m: None)
    return fit_floor_pointer(pairs, "center"), len(grid), len(pairs)


class FloorGridTest(unittest.TestCase):
    def test_grid_covers_the_floor_and_the_map_fits_it(self):
        floor, n_grid, n_pairs = floor_base()
        self.assertGreaterEqual(n_pairs, 0.8 * n_grid)
        for u, v in [(60, 110), (160, 140), (260, 160)]:
            want = true_ticks(u, v, r_floor(v))
            got = floor.to_ticks(u, v)            # floor point itself (no radius)
            self.assertLess(math.hypot(got[0] - want[0], got[1] - want[1]), 1.0)

    def test_floor_map_plus_learning_beats_single_depth_affine_at_new_distances(self):
        floor, _, _ = floor_base()
        affine = center_pointer()
        balls = [floor_ball(u, v) for u, v in [(120, 115), (200, 135)]]        # two training hits
        tests = [floor_ball(u, v) for u, v in [(80, 150), (240, 105), (160, 160), (100, 100)]]
        from src.sensing.calib import fit_depth_pointer

        errs = {}
        for name, base in (("floor", floor), ("affine", affine)):
            samples = [(U, V, r, *true_ticks(U, V, r)) for U, V, r in balls]
            pointer = fit_depth_pointer(base, R0, samples)
            errs[name] = max(math.hypot(*(a - b for a, b in zip(pointer.to_ticks(U, V, r), true_ticks(U, V, r)))) / (r / KT)
                             for U, V, r in tests)   # in ball radii (tilt scale)
        self.assertLess(errs["floor"], 0.5)
        self.assertLess(errs["floor"], 0.5 * errs["affine"])


class FloorBoxTest(unittest.TestCase):
    def test_outside_the_grid_area_the_map_continues_linearly(self):
        from src.sensing.calib import fit_floor_pointer
        # a strongly curved truth sampled only at v 130..178; queried at v 90
        truth = lambda u, v: (400 - 0.5 * u + 0.004 * (v - 150) ** 2, 300 + 0.6 * v)  # noqa: E731
        pairs = [(u, v, *truth(u, v)) for u in range(20, 300, 40) for v in (130, 145, 160, 178)]
        boxed = fit_floor_pointer(pairs, "t")
        free = fit_floor_pointer(pairs, "t")
        free.box = None
        inside = boxed.to_ticks(150, 150)
        self.assertLess(abs(inside[0] - truth(150, 150)[0]) + abs(inside[1] - truth(150, 150)[1]), 2.0)
        edge = boxed.to_ticks(150, 130)
        out = boxed.to_ticks(150, 90)
        slope = boxed.to_ticks(150, 131)
        self.assertAlmostEqual(out[1] - edge[1], -40 * (slope[1] - edge[1]), delta=0.5)  # linear beyond the edge
        self.assertNotAlmostEqual(free.to_ticks(150, 20)[0], boxed.to_ticks(150, 20)[0], delta=1.0)  # positive control: quadratic differs


class StaticSpotTest(unittest.TestCase):
    def _check(self, track):
        import types
        import src.control.demo_run as D
        saved = list(D.FLICKER)
        fake = types.SimpleNamespace(machine=types.SimpleNamespace(aim=None))
        cmd = types.SimpleNamespace(role="A")
        out = []
        try:
            for aim, spot in track:
                fake.machine.aim = aim
                out.append(D.Runner._static_check(fake, cmd, spot))
            return out, list(D.FLICKER[len(saved):])
        finally:
            D.FLICKER[:] = saved

    def test_fixed_point_while_the_servo_walks_is_masked(self):
        # rig 2026-12-15 11:2x: aim -6 pan per frame, 'spot' stuck at (85, 46)
        track = [((378.7 - 6 * i, 346 + 6 * i), (85.0, 46.3)) for i in range(4)]
        out, masked = self._check(track)
        self.assertEqual(out[0], "")
        self.assertTrue(any(o.startswith("static_spot") for o in out[1:3]))
        self.assertGreaterEqual(len(masked), 1)

    def test_positive_control_a_spot_that_follows_the_aim_is_kept(self):
        track = [((378.7 - 6 * i, 346), (85.0 + 7 * i, 46.0)) for i in range(5)]
        out, masked = self._check(track)
        self.assertEqual(out, [""] * 5)
        self.assertEqual(masked, [])


class LocalLearnTest(unittest.TestCase):
    def test_far_hits_do_not_move_near_aims(self):
        # rig 2026-12-15 11:4x: four far-table hits ~20 ticks off the floor map
        import json
        from src.sensing.calib import fit_depth_pointer, fit_local_pointer, load_pointer
        from tools.grid_sweep import make_grid  # noqa: F401  (module import check)
        from src.sensing.calib import AffinePointer
        base = AffinePointer((-0.45, -0.42, 499.0), (-0.09, 0.51, 325.0), "t", 20, 1.0, 2.0)
        far = [(u, v, 15.0, base.to_ticks(u, v)[0], base.to_ticks(u, v)[1] - 20) for u, v in
               ((148, 96), (154, 96), (130, 100), (132, 100))]
        local = fit_local_pointer(base, far)
        near = base.to_ticks(165, 140)
        self.assertLess(abs(local.to_ticks(165, 140)[1] - near[1]), 2.0)          # near: untouched
        self.assertLess(abs(local.to_ticks(140, 98)[1] - (base.to_ticks(140, 98)[1] - 20)), 3.0)  # far: learned
        glob = fit_depth_pointer(base, 15.0, far)                                   # positive control
        self.assertGreater(abs(glob.to_ticks(165, 140, 15.0)[1] - near[1]), 10.0)


class LocalFloorTest(unittest.TestCase):
    def test_floor_spot_samples_correct_the_aim_at_the_ball_contact(self):
        from src.sensing.calib import FloorPointer, fit_local_pointer
        base = FloorPointer((400.0, -0.5, 0.0, 0.0, 0.0, 0.0), (300.0, 0.0, 0.6, 0.0, 0.0, 0.0), "t", 20, 1.0, 2.0)
        # the real floor is 10 tilt ticks lower than the map near (100, 150..165)
        spots = [(u, v, 25.0, base.to_ticks(u, v)[0], base.to_ticks(u, v)[1] - 10) for u, v in
                 ((90, 164), (95, 160), (110, 150), (100, 150))]
        local = fit_local_pointer(base, spots)
        want = base.to_ticks(100, 125, 25.0)[1] - 10          # ball (100, 125) r 25: contact at v 150
        self.assertLess(abs(local.to_ticks(100, 125, 25.0)[1] - want), 2.5)
        self.assertGreater(abs(base.to_ticks(100, 125, 25.0)[1] - want), 5.0)   # positive control: unlearned


class FloorShiftTest(unittest.TestCase):
    def test_a_whole_map_shift_learned_in_one_area_moves_the_other_area_too(self):
        from src.sensing.calib import FloorPointer, fit_local_pointer
        base = FloorPointer((400.0, -0.5, 0.0, 0.0, 0.0, 0.0), (300.0, 0.0, 0.6, 0.0, 0.0, 0.0), "t", 20, 1.0, 2.0)
        far = [(u, v, 15.0, base.to_ticks(u, v)[0] - 3, base.to_ticks(u, v)[1] - 17)
               for u, v in ((130, 100), (150, 96), (140, 98))]
        p = fit_local_pointer(base, far)
        want = base.to_ticks(90, 165)[1] - 17
        self.assertLess(abs(p.to_ticks(90, 165, None)[1] - want), 2.0)
        one = fit_local_pointer(base, far[:1])            # positive control: one sample shifts only half
        self.assertGreater(abs(one.to_ticks(90, 165, None)[1] - want), 5.0)


class StaticDiagonalTest(StaticSpotTest):
    def test_fixed_point_while_pan_and_tilt_walk_together_is_masked(self):
        # rig 2026-12-15 12:5x: servo(+3,-6) steps, 'spot' fixed at (47, 123)
        track = [((457.4 + 3 * i, 365.9 - 6 * i), (47.0, 123.0)) for i in range(3)]
        out, masked = self._check(track)
        self.assertTrue(any(o.startswith("static_spot") for o in out))


class CameraFollowTest(unittest.TestCase):
    """Student 2026-12-15 13:3x: while the ball rolls, the camera turns a little too."""

    def _roll_left(self):
        s = Session()
        _, trace, machine, rows = s.run([(100, 110, 16)], seconds=14, dwell=30.0, roll=-16 / FRAME_S,
                                        roll_window=(5.0, 5.0 + 8 * FRAME_S))
        return trace, rows

    def test_camera_turns_and_the_laser_hits_where_the_ball_stops(self):
        trace, rows = self._roll_left()
        heads = [int(r["head_pan_tick"]) for r in rows]
        self.assertGreater(max(heads) - min(heads), 20)                    # the camera really turned
        self.assertLessEqual(max(heads) - HEAD["center"], 30)              # only a little
        ScenarioTest.assert_hit(self, [x for x in trace if x[0] > 5.0 + 10 * FRAME_S])

    def test_positive_control_without_the_camera_the_ball_is_lost(self):
        import src.control.demo_run as D
        saved, D.HEAD_FOLLOW_MAX = D.HEAD_FOLLOW_MAX, 0
        try:
            trace, rows = self._roll_left()
        finally:
            D.HEAD_FOLLOW_MAX = saved
        self.assertTrue(any("lost" in r["event"] for r in rows))
        with self.assertRaises(Exception):
            ScenarioTest.assert_hit(self, [x for x in trace if x[0] > 5.0 + 10 * FRAME_S])


class KeepTargetTest(unittest.TestCase):
    """Rig 13:3x: during a roll left the camera turned and a second ball (off-screen before) took role A."""

    def _run(self):
        s = Session()
        _, trace, machine, rows = s.run([(100, 110, 16), (-55, 125, 20)], seconds=14, dwell=30.0,
                                        roll=-16 / FRAME_S, roll_window=(5.0, 5.0 + 6 * FRAME_S))
        return trace, rows

    def test_the_rolled_ball_stays_the_target(self):
        trace, rows = self._run()
        late = [r for r in rows if float(r["t"]) > 5.0 + 9 * FRAME_S and r["u_px"]]
        self.assertTrue(late)
        self.assertTrue(all(float(r["u_px"]) > -20 for r in late), [r["u_px"] for r in late][:5])   # premise: not the edge ball
        self.assertGreaterEqual(max(int(r["n_balls"]) for r in rows), 2)                            # premise: 2nd ball came into view

    def test_positive_control_left_to_right_roles_switch_to_the_edge_ball(self):
        import src.control.demo_run as D
        D.KEEP_TARGET[0] = False
        try:
            trace, rows = self._run()
        finally:
            D.KEEP_TARGET[0] = True
        late = [r for r in rows if float(r["t"]) > 5.0 + 9 * FRAME_S and r["u_px"]]
        self.assertTrue(any(float(r["u_px"]) < -20 for r in late))


class HoldForHitTest(unittest.TestCase):
    """Rig 13:4x L3: A converged 0.67 -> 0.52 r when its 5 s dwell ended. The dwell waits for a hit."""

    def _run(self, hold):
        import src.control.demo_run as D
        global VISIBLE_ON_BALL
        saved = (VISIBLE_ON_BALL, D.SERVO_MAX_TICKS, D.SERVO_BIG_TICKS, D.HOLD_FOR_HIT_S[0])
        VISIBLE_ON_BALL, D.SERVO_MAX_TICKS, D.SERVO_BIG_TICKS, D.HOLD_FOR_HIT_S[0] = True, 1, 1e9, hold
        try:   # slow servo, like 0.8 s frames on the rig
            _, _, _, rows = Session(learn=False).run([(200, 130, 24)], seconds=20, dwell=1.0)
        finally:
            VISIBLE_ON_BALL, D.SERVO_MAX_TICKS, D.SERVO_BIG_TICKS, D.HOLD_FOR_HIT_S[0] = saved
        return [float(r["err_ratio"]) for r in rows if r["err_ratio"]]

    def test_dwell_waits_for_a_measured_hit(self):
        self.assertLessEqual(min(self._run(8.0)), 0.5)

    def test_positive_control_without_the_hold_it_ends_before_the_hit(self):
        self.assertGreater(min(self._run(0.0)), 0.5)


class SettleResetTest(unittest.TestCase):
    """Rig 14:0x TRAIN: after a roll stopped, the search state of the old place was kept (no peek
    at the new place, or a peek walking from the old aim)."""

    def setUp(self):   # side peeks are opt-in since 14:4x; these tests cover them
        import src.control.demo_run as D
        self._peek_saved, D.PEEK_ENABLED[0] = D.PEEK_ENABLED[0], True

    def tearDown(self):
        import src.control.demo_run as D
        D.PEEK_ENABLED[0] = self._peek_saved

    def _events_after_settle(self):
        _, _, _, rows = Session().run([(100, 110, 16)], seconds=16, dwell=30.0, roll=16 / FRAME_S,
                                      roll_window=(5.0, 5.0 + 4 * FRAME_S))
        settle = next(float(r["t"]) for r in rows if "track_settle" in r["event"])
        return [r["event"] for r in rows if float(r["t"]) > settle and r["event"]]

    def test_the_new_place_is_searched_from_its_own_aim(self):
        # before the fix the only event after the settle was "point" (checked 14:1x with git stash)
        events = self._events_after_settle()
        self.assertTrue(any(e.startswith(("peek", "hunt")) or "learn" in e or "servo" in e for e in events), events)


class PeekBackTest(unittest.TestCase):
    """Rig 14:4x: a good first aim (dot hidden on the ball) was left for peeks and tilt hunts."""
    BOXES = [(100, 240, 40, 160)]   # hides every spot around the ball (on the ball it is hidden anyway)

    def setUp(self):   # side peeks are opt-in since 14:4x; these tests cover them
        import src.control.demo_run as D
        self._peek_saved, D.PEEK_ENABLED[0] = D.PEEK_ENABLED[0], True

    def tearDown(self):
        import src.control.demo_run as D
        D.PEEK_ENABLED[0] = self._peek_saved


    def test_after_the_peeks_the_laser_returns_to_the_first_aim_and_stays(self):
        _, trace, _, rows = Session().run([(170, 100, 14)], seconds=20, dwell=30.0, occluders=self.BOXES)
        events = [r["event"] for r in rows if r["event"]]
        self.assertIn("peek_hold", events)
        self.assertFalse(any(e.startswith("hunt") for e in events), events)
        late = [x for x in trace if x[0] > 15.0 and x[3]]
        self.assertTrue(late)
        self.assertLess(max(x[4] for x in late), 0.5)        # on the ball, held

    def test_positive_control_with_hunts_the_laser_leaves_the_ball(self):
        import src.control.demo_run as D
        D.HUNT_ENABLED[0] = True
        try:
            _, trace, _, rows = Session().run([(170, 100, 14)], seconds=20, dwell=30.0, occluders=self.BOXES)
        finally:
            D.HUNT_ENABLED[0] = False
        self.assertTrue(any(r["event"].startswith("hunt") for r in rows))
        late = [x for x in trace if x[0] > 15.0 and x[3]]
        self.assertTrue(not late or max(x[4] for x in late) > 0.5)   # swept off the ball


class HoldAimTest(unittest.TestCase):
    """Student 14:4x: when the aim is judged the center, stop there (no side peeks back and forth)."""

    def _run(self):
        _, trace, _, rows = Session().run([(170, 100, 14)], seconds=16, dwell=30.0,
                                          occluders=PeekBackTest.BOXES)
        return trace, rows

    def test_the_laser_stays_where_it_first_aimed(self):
        trace, rows = self._run()
        self.assertFalse(any(r["event"].startswith(("peek", "hunt")) for r in rows))
        pans = {r["pan_tick"] for r in rows if r["phase"] == "point" and r["laser_on"] == "1"}
        self.assertEqual(len(pans), 1, pans)                                  # never moved while ON
        self.assertLess(max(x[4] for x in trace if x[3]), 0.5)               # and it is on the ball

    def test_positive_control_with_peeks_the_laser_moves(self):
        import src.control.demo_run as D
        D.PEEK_ENABLED[0] = True
        try:
            trace, rows = self._run()
        finally:
            D.PEEK_ENABLED[0] = False
        self.assertTrue(any(r["event"].startswith("peek") for r in rows))


class StaleAfterCamMoveTest(unittest.TestCase):
    """Log review 16:1x: the first frame after a cam(...) move was taken before the move."""

    def test_a_frame_from_before_the_camera_turn_is_dropped(self):
        from types import SimpleNamespace
        from src.control.demo_run import Runner
        from tests.test_demo_run import LIMITS
        seen = []
        runner = Runner(detect=lambda img: seen.append(img) or [], rig=SimpleNamespace(current={"head_pan": 462}),
                        interlock=None, machine=None, limits=LIMITS, writer=None, clock=lambda: 10.0)
        runner._head_moved_at = 10.0
        try:
            runner.process("old", 9.9)        # taken before the turn: dropped before any detection
        except Exception:
            pass
        self.assertEqual(seen, [])
        try:
            runner.process("new", 10.5)       # positive control: a later frame goes on to detection
        except Exception:
            pass
        self.assertEqual(seen, ["new"])
