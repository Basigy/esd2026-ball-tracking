"""End-to-end demo runner in a simulated world (fake bus, fake laser, painted spot).

The simulated laser spot lands at pointer^-1(commanded ticks) + bias. With zero
bias the measured error must be small; with a bias of 0.8 r the same pipeline
must report misses (positive control). Logs must pass check_demo_log.
"""

import json
import csv
import io
import tempfile
import unittest
from pathlib import Path

import numpy as np

from hw.laser import FakeLaser, LaserInterlock
from hw.limits import load_axis_limits
from hw.pca9685 import PCA9685, FakeBus, ServoRig
from src.control.demo_machine import DemoMachine, MachineConfig
from src.control.demo_run import FIELDS, LASER_AXES, Runner
from src.sensing.calib import fit_affine_pointer
from tools.check_demo_log import check
from tools.score_demo_runs import score

LIMITS = load_axis_limits(Path(__file__).parent / "fixtures" / "axis-limits-test.json")
TRUE = lambda u, v: (330 - 0.2 * u, 290 + 0.15 * v)  # noqa: E731 pixel -> ticks
INV = lambda p, t: ((330 - p) / 0.2, (t - 290) / 0.15)  # noqa: E731


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class World:
    def __init__(self, balls, bias=(0.0, 0.0), radius=10):
        self.balls, self.bias, self.r = balls, bias, radius

    def frame(self, rig, laser_on, visible=True):
        img = np.full((180, 320, 3), 40, np.uint8)
        if visible:
            for u, v in self.balls:
                yy, xx = np.ogrid[:180, :320]
                img[(xx - u) ** 2 + (yy - v) ** 2 <= self.r ** 2] = (60, 200, 200)
        if laser_on and "laser_pan" in rig.current:
            su, sv = INV(rig.current["laser_pan"], rig.current["laser_tilt"])
            su, sv = int(round(su + self.bias[0])), int(round(sv + self.bias[1]))
            img[sv - 1:sv + 2, su - 1:su + 2] = (40, 40, 255)
        return img

    def detect(self, visible):
        return [[u - self.r, v - self.r, u + self.r, v + self.r, 0.9] for u, v in self.balls] if visible else []


def simulate(world, sequence=("A",), frames=30, hide=(), dwell=30.0, refine_max=2, slope=1.0):
    clock = Clock()
    # slope > 1: the pointer over-estimates ticks per pixel, so each correction undershoots
    true_scaled = lambda u, v: (330 - 0.2 * slope * u, 290 + 0.15 * slope * v)  # noqa: E731
    pairs = [(u, v, *true_scaled(u, v)) for u, v in [(160, 90), (80, 40), (240, 40), (80, 140), (240, 140)]]
    pointer = fit_affine_pointer(pairs, "sim")
    laser = FakeLaser()
    interlock = LaserInterlock(laser, clock=clock, throttle_reader=lambda: 0)
    interlock.arm()
    rig = ServoRig(PCA9685(FakeBus(), sleep=lambda s: None), LIMITS, sleep=lambda s: None, warn=lambda m: None)
    rig.home(LASER_AXES)
    machine = DemoMachine(MachineConfig(sequence=sequence, dwell_s=dwell, refine_max=refine_max), pointer, lambda a: False)
    stream = io.StringIO()
    writer = csv.DictWriter(stream, FIELDS)
    writer.writeheader()
    state = {"visible": True}
    runner = Runner(detect=lambda img: world.detect(state["visible"]), rig=rig, interlock=interlock,
                    machine=machine, limits=LIMITS, writer=writer, clock=clock, log=lambda m: None)
    machine.in_workspace = runner.in_workspace
    for i in range(frames):
        clock.t += 1 / 3
        state["visible"] = i not in hide
        image = world.frame(rig, laser.is_on, state["visible"])
        runner.process(image, clock.t)
        interlock.watchdog()
    path = Path(tempfile.mkdtemp()) / "demo.csv"
    path.write_text(stream.getvalue(), encoding="utf-8")
    return path, laser, machine


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


class DemoRunTest(unittest.TestCase):
    def test_l1_accurate_pointing_scores_hits_and_log_passes(self):
        path, laser, _ = simulate(World([(150, 100)]))
        self.assertEqual(check(path)[0], [])
        result = score(path, 0.5)
        self.assertGreater(result["on_measured"], 3)
        self.assertEqual(result["unobserved"], 0)
        self.assertEqual(result["hit_rate"], 1.0)
        self.assertIn("on", laser.states)

    def test_positive_control_biased_laser_is_scored_as_miss_without_refine(self):
        path, _, _ = simulate(World([(150, 100)], bias=(8.0, 0.0)), refine_max=0)
        result = score(path, 0.5)
        self.assertGreater(result["on_measured"], 3)
        self.assertEqual(result["hit_rate"], 0.0)
        self.assertGreater(result["err_ratio_mean"], 0.6)
        self.assertEqual(result["refines"], 0)

    def test_refine_corrects_a_biased_one_shot_aim(self):
        # Rig 2026-12-15 01:18: one-shot aim missed by 0.77 r; the same bias here.
        path, laser, machine = simulate(World([(150, 100)], bias=(8.0, 0.0)))
        result = score(path, 0.5)
        self.assertGreater(result["first_shot_err_ratio"], 0.6)  # premise: the first shot misses
        self.assertGreaterEqual(result["refines"], 1)
        self.assertEqual(result["final_hit_rate"], 1.0)
        rows = read_rows(path)
        moves = [r for r in rows if "refine" in r["event"] or "servo" in r["event"]]
        self.assertTrue(moves)
        self.assertEqual(check(path)[0], [])  # correction rows must not look like "ON in settle"

    def test_far_miss_outside_the_ball_roi_is_found_and_refined(self):
        # spot 4 r away: outside the 2.5 r ball ROI but inside the frame
        path, _, _ = simulate(World([(150, 100)], bias=(40.0, 0.0)))
        result = score(path, 0.5)
        self.assertGreater(result["first_shot_err_ratio"], 3.0)  # premise: found far away
        self.assertGreaterEqual(result["refines"], 1)
        self.assertEqual(result["final_hit_rate"], 1.0)

    def test_binding_tilt_still_converges_to_the_hit(self):
        # Rig 2026-12-15 02:45: binding tilt moved the spot far less than commanded; 2 OFF corrections
        # stopped at 0.82 r. The ON servo measures the real response and keeps going.
        world = World([(160, 90)], bias=(30.0, 0.0))
        none, _, _ = simulate(world, refine_max=0, slope=0.4, frames=40)
        servo, _, _ = simulate(world, refine_max=8, slope=0.4, frames=40)
        self.assertLess(score(none, 0.5)["final_hit_rate"], 0.5)   # premise / positive control
        result = score(servo, 0.5)
        self.assertGreater(result["refines"], 2)
        self.assertEqual(result["final_hit_rate"], 1.0)

    def test_moves_with_the_laser_on_are_small(self):
        # student 2026-12-15 03:3x: only corrections <= SERVO_MAX_TICKS per axis may run with the laser ON
        import hw.pca9685 as pmod
        from src.control.demo_run import SERVO_MAX_TICKS
        lasers, on_moves, off_moves = [], [], []
        original_laser, original_ramp = FakeLaser.__init__, pmod.ServoRig._ramp

        def capture(self_, *a, **k):
            original_laser(self_, *a, **k)
            lasers.append(self_)

        def guarded(rig_self, goal):
            step = max(abs(goal[a] - rig_self.current.get(a, goal[a])) for a in goal)
            (on_moves if lasers and lasers[0].is_on else off_moves).append(step)
            return original_ramp(rig_self, goal)

        FakeLaser.__init__, pmod.ServoRig._ramp = capture, guarded
        try:
            simulate(World([(150, 100)], bias=(8.0, 0.0)))
        finally:
            FakeLaser.__init__, pmod.ServoRig._ramp = original_laser, original_ramp
        self.assertTrue(on_moves)                   # premise: the servo corrected with the laser ON
        self.assertLessEqual(max(on_moves), SERVO_MAX_TICKS + 0.5)
        self.assertGreater(max(off_moves), SERVO_MAX_TICKS)  # the big first move ran with the laser OFF

    def test_l2_occlusion_turns_laser_off_and_reacquires(self):
        path, _, _ = simulate(World([(150, 100)]), frames=55, hide=range(10, 14))
        rows = read_rows(path)
        for i in range(10, 14):
            self.assertEqual(rows[i]["laser_on"], "0")
        result = score(path, 0.5)
        self.assertEqual(result["reacquire_n"], 1)
        after = rows[14:]
        self.assertIn("1", [r["laser_on"] for r in after])
        # accumulated ON budget (LASER_MAX_ON_S, OFF gap < 3 s cooldown) then forces OFF
        self.assertIn("max_on", [r["laser_reason"] for r in after])

    def test_l3_points_a_then_b(self):
        path, _, machine = simulate(World([(80, 100), (230, 100)]), sequence=("A", "B"), frames=40, dwell=2.0)
        rows = read_rows(path)
        roles_on = [r["role"] for r in rows if r["laser_on"] == "1"]
        self.assertEqual(roles_on[0], "A")
        self.assertEqual(roles_on[-1], "B")
        self.assertEqual(machine.phase, "done")
        self.assertEqual(score(path, 0.5)["hit_rate"], 1.0)

    def test_l3_ball_b_gets_its_own_on_budget(self):
        # Before 2026-12-15 02:3x: A burned the shared 5 s budget and B went dark (cooldown).
        path, _, _ = simulate(World([(80, 100), (240, 100)], bias=(8.0, 0.0)), sequence=("A", "B"), frames=60, dwell=4.0)
        rows = read_rows(path)
        b_on = [r for r in rows if r["role"] == "B" and r["phase"] == "point"]
        self.assertTrue(b_on)
        self.assertNotIn("cooldown", [r["laser_reason"] for r in b_on[:8]])

    def test_check_demo_log_catches_corruption(self):
        path, _, _ = simulate(World([(150, 100)]), frames=10)
        rows = path.read_text().splitlines()
        rows.pop(5)  # drop one row -> tick gap
        bad = path.with_name("bad.csv")
        bad.write_text("\n".join(rows) + "\n")
        self.assertTrue(check(bad)[0])


if __name__ == "__main__":
    unittest.main()


class CliGuardTest(unittest.TestCase):
    def test_auto_arm_refused_without_dry_run(self):
        from src.control.demo_run import parse_args

        with self.assertRaises(SystemExit):
            parse_args(["--csi", "--scenario", "L1", "--pointer", "x.json", "--auto-arm"])
        args = parse_args(["--csi", "--scenario", "L1", "--pointer", "x.json", "--auto-arm", "--dry-run"])
        self.assertTrue(args.auto_arm)


class MissingPointerTest(unittest.TestCase):
    def test_missing_pointer_refuses_without_creating_a_log_folder(self):
        import tempfile
        from src.control.demo_run import main
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "run"
            with self.assertRaises(SystemExit) as ctx:
                main(["--video", "x.mp4", "--scenario", "L1", "--pointer", str(Path(tmp) / "none.json"),
                      "--limits", str(Path(__file__).parent / "fixtures" / "axis-limits-test.json"),
                      "--dry-run", "--out", str(out)])
            self.assertIn("not found", str(ctx.exception))
            self.assertFalse(out.exists())


def simulate_search(use_search=True, frames=60, ball_pose="right", derive=False):
    """Ball visible only when the camera tower is at the given pose."""
    from src.control.demo_run import Pose, Search

    clock = Clock()
    pairs = [(u, v, *TRUE(u, v)) for u, v in [(160, 90), (80, 40), (240, 40), (80, 140), (240, 140)]]
    pointer = fit_affine_pointer(pairs, "sim")
    heads = {"center": {"head_pan": 307, "head_tilt": 290}, "left": {"head_pan": 322, "head_tilt": 290},
             "right": {"head_pan": 292, "head_tilt": 290}}
    poses = [Pose(name, heads[name], pointer) for name in ("center", "left", "right")]
    if derive:  # left/right uncalibrated: shift the center pointer by the camera turn
        from src.control.demo_run import derive_pose_pointer
        from src.sensing.calib import AffinePointer

        poses = [poses[0]] + [Pose(n, heads[n], AffinePointer.from_json(derive_pose_pointer(poses[0], n, heads[n]["head_pan"])))
                              for n in ("left", "right")]
    laser = FakeLaser()
    interlock = LaserInterlock(laser, clock=clock, throttle_reader=lambda: 0)
    interlock.arm()
    rig = ServoRig(PCA9685(FakeBus(), sleep=lambda s: None), LIMITS, sleep=lambda s: None, warn=lambda m: None)
    rig.home()
    world = World([(150, 100)])
    machine = DemoMachine(MachineConfig(sequence=("A",), dwell_s=30.0), pointer, lambda a: False)
    stream = io.StringIO()
    writer = csv.DictWriter(stream, FIELDS)
    writer.writeheader()
    search = Search(poses, look_s=1.0, settle_s=0.5) if use_search else None

    def visible():
        return rig.current["head_pan"] == heads[ball_pose]["head_pan"]

    moves_with_laser_on = []
    original = rig._ramp_together

    def guarded(goal):
        if any(axis.startswith("head") for axis in goal) and laser.is_on:
            moves_with_laser_on.append(goal)
        return original(goal)

    rig._ramp_together = guarded
    runner = Runner(detect=lambda img: world.detect(visible()), rig=rig, interlock=interlock, machine=machine,
                    limits=LIMITS, writer=writer, clock=clock, log=lambda m: None, search=search)
    machine.in_workspace = runner.in_workspace
    for _ in range(frames):
        clock.t += 1 / 3
        runner.process(world.frame(rig, laser.is_on, visible()), clock.t)
        interlock.watchdog()
    path = Path(tempfile.mkdtemp()) / "demo.csv"
    path.write_text(stream.getvalue(), encoding="utf-8")
    return path, laser, moves_with_laser_on


class SearchTest(unittest.TestCase):
    def test_camera_search_finds_the_ball_at_another_pose_and_hits(self):
        path, laser, moves_on = simulate_search()
        self.assertEqual(check(path)[0], [])
        rows = read_rows(path)
        events = " ".join(r["event"] for r in rows)
        self.assertIn("search:left", events)
        self.assertIn("search:right", events)
        on_rows = [r for r in rows if r["laser_on"] == "1"]
        self.assertTrue(on_rows)
        self.assertTrue(all(r["pose"] == "right" for r in on_rows))
        self.assertEqual(score(path, 0.5)["final_hit_rate"], 1.0)
        self.assertEqual(moves_on, [])  # camera never moved with the laser ON

    def test_derived_pose_pointer_first_misses_then_refine_hits(self):
        path, _, moves_on = simulate_search(derive=True)
        result = score(path, 0.5)
        self.assertGreater(result["first_shot_err_ratio"], 1.0)  # premise: derived pointer is off here
        self.assertEqual(result["final_hit_rate"], 1.0)
        self.assertEqual(moves_on, [])

    def test_positive_control_without_search_never_sees_the_ball(self):
        path, laser, _ = simulate_search(use_search=False)
        self.assertNotIn("on", laser.states)

    def test_search_stops_moving_once_the_ball_is_pointed(self):
        path, _, _ = simulate_search(ball_pose="center")
        rows = read_rows(path)
        self.assertFalse(any("search:" in r["event"] for r in rows))


class DepthWorld(World):
    """Spot lands where the laser meets the ball's depth: parallax shift grows with radius."""

    def __init__(self, ball, radius, k=(1.0, 0.8), r_cal=10):
        super().__init__([ball], radius=radius)
        self.shift = (k[0] * (radius - r_cal), k[1] * (radius - r_cal))

    def frame(self, rig, laser_on, visible=True):
        saved = dict(rig.current)
        if laser_on:
            rig.current["laser_pan"] = saved["laser_pan"] - self.shift[0]
            rig.current["laser_tilt"] = saved["laser_tilt"] - self.shift[1]
        try:
            return super().frame(rig, laser_on, visible)
        finally:
            rig.current.update(saved)


def first_shot_errors(learn, runs):
    from src.control.demo_run import Learner

    pairs = [(u, v, *TRUE(u, v)) for u, v in [(160, 90), (80, 40), (240, 40), (80, 140), (240, 140)]]
    base = fit_affine_pointer(pairs, "sim")
    learner = Learner(base, 10.0) if learn else None
    errors = []
    for ball, radius in runs:
        clock = Clock()
        world = DepthWorld(ball, radius)
        laser = FakeLaser()
        interlock = LaserInterlock(laser, clock=clock, throttle_reader=lambda: 0)
        interlock.arm()
        rig = ServoRig(PCA9685(FakeBus(), sleep=lambda s: None), LIMITS, sleep=lambda s: None, warn=lambda m: None)
        rig.home(LASER_AXES)
        pointer = learner.pointer if learner else base
        machine = DemoMachine(MachineConfig(sequence=("A",), dwell_s=3.0), pointer, lambda a: False)
        stream = io.StringIO()
        writer = csv.DictWriter(stream, FIELDS)
        writer.writeheader()
        runner = Runner(detect=lambda img: world.detect(True), rig=rig, interlock=interlock, machine=machine,
                        limits=LIMITS, writer=writer, clock=clock, log=lambda m: None, learner=learner)
        machine.in_workspace = runner.in_workspace
        for _ in range(25):
            clock.t += 1 / 3
            runner.process(world.frame(rig, laser.is_on), clock.t)
            interlock.watchdog()
        path = Path(tempfile.mkdtemp()) / "demo.csv"
        path.write_text(stream.getvalue(), encoding="utf-8")
        errors.append(score(path, 0.5)["first_shot_err_ratio"])
    return errors, learner


class ClampTest(unittest.TestCase):
    def test_aim_just_past_the_limit_is_clamped_but_far_out_is_refused(self):
        from src.control.demo_machine import DemoMachine, MachineConfig

        runner = Runner(detect=None, rig=None, interlock=None, machine=None, limits=LIMITS, writer=None,
                        clock=lambda: 0.0)
        lo = LIMITS["laser_pan"].min_tick
        self.assertEqual(runner.clamp_aim((lo - 20, 300), 30), (lo, 300))
        self.assertIsNone(runner.clamp_aim((lo - 40, 300), 30))

        class P:
            def to_ticks(self, u, v, r=None):
                return (lo - 20, 300)

        from src.control.targets import Ball
        machine = DemoMachine(MachineConfig(), P(), runner.in_workspace, clamp=runner.clamp_aim)
        ball = Ball(100, 100, 10, 0.9)
        machine.step(0.0, {"A": ball}, 0.0)
        cmd = machine.step(0.3, {"A": ball}, 0.3)
        self.assertEqual(cmd.move_to, (lo, 300))
        machine2 = DemoMachine(MachineConfig(), P(), runner.in_workspace)  # positive control: no clamp
        machine2.step(0.0, {"A": ball}, 0.0)
        self.assertEqual(machine2.step(0.3, {"A": ball}, 0.3).event, "outside_workspace")


class LearnTest(unittest.TestCase):
    RUNS = [((150, 100), 16), ((110, 80), 13), ((190, 120), 16), ((130, 90), 13)]

    def test_learning_from_hits_shrinks_the_first_shot_error_at_new_distances(self):
        errors, learner = first_shot_errors(True, self.RUNS)
        baseline, _ = first_shot_errors(False, self.RUNS)
        self.assertGreater(errors[0], 1.0)       # premise: affine-only first shot misses at a new depth
        for learned, plain in zip(errors[1:], baseline[1:]):
            self.assertLess(learned, 0.7 * plain)  # every later first shot is clearly better
        self.assertLess(errors[2], 0.5)          # same distance as run 1: first shot already hits
        self.assertGreaterEqual(len(learner.pointer.samples), 4)  # every near spot is a sample
        self.assertGreater(learner.pointer.base.k[0], 0.3)  # learned a positive parallax slope (true 1.0)

    def test_positive_control_without_learning_keeps_missing(self):
        errors, _ = first_shot_errors(False, self.RUNS)
        self.assertGreater(min(errors), 0.8)


class SpotBorderTest(unittest.TestCase):
    def _pair(self, x, y):
        import numpy as np
        off = np.full((180, 320, 3), 90, np.uint8)
        on = off.copy()
        on[y - 1:y + 2, x - 1:x + 2] = (60, 60, 255)
        return off, on

    def test_full_frame_fallback_ignores_spots_at_the_border(self):
        from src.control.demo_run import measure_spot
        from src.control.targets import Ball
        ball = Ball(196, 117, 18, 0.9)
        off, on = self._pair(318, 87)          # rig 02:52: false spot 2 px from the edge
        self.assertIsNone(measure_spot(off, on, ball))
        off, on = self._pair(290, 87)          # positive control: same spot inside the border is found
        self.assertEqual(tuple(round(c) for c in measure_spot(off, on, ball)), (290, 87))


class HuntTest(unittest.TestCase):
    def setUp(self):   # the tilt hunt is opt-in since 14:4x; these tests cover the hunt itself
        import src.control.demo_run as D
        self._hunt_saved, D.HUNT_ENABLED[0] = D.HUNT_ENABLED[0], True
        self._peek_saved, D.PEEK_ENABLED[0] = D.PEEK_ENABLED[0], True

    def tearDown(self):
        import src.control.demo_run as D
        D.HUNT_ENABLED[0] = self._hunt_saved
        D.PEEK_ENABLED[0] = self._peek_saved

    # Rig 2026-12-15 02:56: tilt aim put the spot below the frame; nothing to refine from.
    def _run(self):
        world = World([(150, 130)], bias=(0.0, 70.0))   # spot lands at v~200, out of the 180-px frame
        path, _, _ = simulate(world, refine_max=8, frames=45)
        return path

    def test_tilt_hunt_brings_the_spot_into_view_then_refine_hits(self):
        path = self._run()
        events = " ".join(r["event"] for r in read_rows(path))
        self.assertIn("hunt1", events)
        self.assertEqual(check(path)[0], [])
        self.assertEqual(score(path, 0.5)["final_hit_rate"], 1.0)

    def test_positive_control_without_hunt_never_sees_the_spot(self):
        import src.control.demo_run as D
        saved = D.HUNT_TILT
        D.HUNT_TILT = ()
        try:
            path = self._run()
        finally:
            D.HUNT_TILT = saved
        rows = [r for r in read_rows(path) if r["spot_measured"] == "1"]
        self.assertTrue(rows)
        self.assertTrue(all(r["spot_found"] == "0" for r in rows))


class HoldAfterSeenTest(unittest.TestCase):
    def setUp(self):   # the tilt hunt is opt-in since 14:4x; these tests cover the hunt itself
        import src.control.demo_run as D
        self._hunt_saved, D.HUNT_ENABLED[0] = D.HUNT_ENABLED[0], True
        self._peek_saved, D.PEEK_ENABLED[0] = D.PEEK_ENABLED[0], True

    def tearDown(self):
        import src.control.demo_run as D
        D.HUNT_ENABLED[0] = self._hunt_saved
        D.PEEK_ENABLED[0] = self._peek_saved

    def test_no_hunt_once_a_spot_was_seen_for_this_target(self):
        from types import SimpleNamespace
        runner = Runner(detect=None, rig=None, interlock=None, machine=SimpleNamespace(aim=(300, 350)),
                        limits=LIMITS, writer=None, clock=lambda: 0.0)
        cmd = SimpleNamespace(phase="point", role="A", ball=None)   # no ball: no peek, straight to the hunt
        calls = []
        runner.machine.nudge = lambda now, aim, label: calls.append(aim)
        runner._spot_seen = True
        for _ in range(4):
            self.assertEqual(runner._hunt_step(True, None, cmd), "")
        self.assertEqual(calls, [])
        runner._spot_seen = False             # positive control: never seen -> probes
        runner._hunt_step(True, None, cmd)
        runner._hunt_step(True, None, cmd)
        self.assertEqual(calls[0], (300, 335))   # first probe: 15 ticks up


class LiveViewTest(unittest.TestCase):
    def test_stream_serves_the_published_annotated_frame(self):
        import socket
        import urllib.request
        from src.control.live_view import LiveView
        from src.control.targets import Ball

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        view = LiveView(port).start()
        try:
            img = np.full((180, 320, 3), 40, np.uint8)
            view.publish(img, {"ball": Ball(100, 90, 12, 0.9), "spot": (104, 92), "phase": "point",
                               "laser_on": True, "status": "spot err 0.30 r  HIT", "pose": "right"})
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/stream", timeout=3) as resp:
                head = resp.read(200)
            self.assertIn(b"Content-Type: image/jpeg", head)
            self.assertIn(b"\xff\xd8", head)        # JPEG start marker
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3) as resp:
                self.assertIn(b'src="/stream"', resp.read())
        finally:
            view.close()


def train_session(placements, frames_each=30, learner=None):
    from src.control.demo_run import Learner

    pairs = [(u, v, *TRUE(u, v)) for u, v in [(160, 90), (80, 40), (240, 40), (80, 140), (240, 140)]]
    base = fit_affine_pointer(pairs, "sim")
    learner = learner or Learner(base, 10.0)
    clock = Clock()
    laser = FakeLaser()
    interlock = LaserInterlock(laser, clock=clock, throttle_reader=lambda: 0)
    interlock.arm()
    rig = ServoRig(PCA9685(FakeBus(), sleep=lambda s: None), LIMITS, sleep=lambda s: None, warn=lambda m: None)
    rig.home(LASER_AXES)
    machine = DemoMachine(MachineConfig(sequence=("A",), dwell_s=1.0, train=True), learner.pointer, lambda a: False)
    stream = io.StringIO()
    writer = csv.DictWriter(stream, FIELDS)
    writer.writeheader()
    worlds = [DepthWorld(ball, radius) for ball, radius in placements]
    state = {"world": worlds[0]}
    runner = Runner(detect=lambda img: state["world"].detect(True), rig=rig, interlock=interlock, machine=machine,
                    limits=LIMITS, writer=writer, clock=clock, log=lambda m: None, learner=learner, train=True)
    machine.in_workspace = runner.in_workspace
    for world in worlds:
        state["world"] = world
        for _ in range(frames_each):
            clock.t += 1 / 3
            runner.process(world.frame(rig, laser.is_on), clock.t)
            interlock.watchdog()
    return learner, [r for r in csv.DictReader(io.StringIO(stream.getvalue()))]


class TrainTest(unittest.TestCase):
    PLACEMENTS = [((150, 100), 16), ((110, 80), 12), ((200, 120), 14), ((130, 60), 18)]

    def test_train_probes_each_placement_and_collects_many_samples(self):
        learner, rows = train_session(self.PLACEMENTS)
        events = " ".join(r["event"] for r in rows)
        self.assertEqual(events.count("train_next"), len(self.PLACEMENTS))
        self.assertIn("goal4", events)
        self.assertGreaterEqual(len(learner.pointer.samples), 4 * len(self.PLACEMENTS))
        self.assertTrue(all(r["laser_on"] == "0" for r in rows if r["phase"] in ("move", "settle")))
        firsts = [float(r["t"]) for r in rows if "confirmed" in r["event"]]
        nexts = [float(r["t"]) for r in rows if "train_next" in r["event"]]
        self.assertLess(max(b - a for a, b in zip(firsts, nexts)), 6.0)  # one placement in a few seconds

    def test_trained_pointer_first_shot_beats_untrained_at_a_new_placement(self):
        from src.control.demo_run import Learner

        learner, _ = train_session(self.PLACEMENTS)
        new = ((170, 90), 15)
        trained = Learner(learner.base, 10.0)
        trained.pointer = learner.pointer
        pan, tilt = learner.pointer.to_ticks(new[0][0], new[0][1], new[1])
        plain = learner.base.to_ticks(*new[0])
        world = DepthWorld(*new)
        true_pan = TRUE(*new[0])[0] + world.shift[0]   # spot = INV(pan - shift)
        true_tilt = TRUE(*new[0])[1] + world.shift[1]
        trained_err = ((pan - true_pan) ** 2 + (tilt - true_tilt) ** 2) ** 0.5
        plain_err = ((plain[0] - true_pan) ** 2 + (plain[1] - true_tilt) ** 2) ** 0.5
        self.assertGreater(plain_err, 3.0)                 # premise: untrained aim is off at this depth
        self.assertLess(trained_err, 0.3 * plain_err)      # training removed most of it


class LoneBallRoleTest(unittest.TestCase):
    def test_single_role_survives_a_jump_but_two_roles_keep_the_gate(self):
        from src.control.targets import Ball, TargetTracker

        tracker = TargetTracker()
        tracker.update([Ball(150, 100, 15, 0.9)])
        self.assertIn("A", tracker.update([Ball(40, 60, 15, 0.9)]))        # moved by hand: still A
        two = TargetTracker()
        two.update([Ball(80, 100, 15, 0.9), Ball(230, 100, 15, 0.9)])
        self.assertEqual(two.update([Ball(150, 20, 15, 0.9)]), {})          # positive control: gate holds


class RigLessonsTest(unittest.TestCase):
    def test_robust_fit_ignores_stuck_tilt_samples(self):
        from src.sensing.calib import fit_depth_pointer

        pairs = [(u, v, *TRUE(u, v)) for u, v in [(160, 90), (80, 40), (240, 40), (80, 140), (240, 140)]]
        base = fit_affine_pointer(pairs, "sim")
        good = [(u, v, 10.0, *TRUE(u, v)) for u, v in [(100, 60), (140, 80), (180, 100), (220, 120), (120, 130), (200, 50)]]
        stuck = [(150, 80, 10.0, TRUE(150, 80)[0], TRUE(150, 80)[1] + d) for d in (20, 40, 60, 80)]
        clean = fit_depth_pointer(base, 10.0, good + stuck)
        plain = fit_depth_pointer(base, 10.0, good + stuck, outlier_min_ticks=1e9)  # positive control: no rejection
        target = TRUE(150, 100)
        err = lambda p: abs(p.to_ticks(150, 100, 10.0)[1] - target[1])  # noqa: E731
        self.assertGreater(err(plain), 3.0)
        self.assertLess(err(clean), 1.0)

    def test_stuck_tilt_is_flagged_not_learned_and_reapproached(self):
        from types import SimpleNamespace
        from src.control.demo_run import STUCK_BELOW_TICKS, STUCK_FAR_TICKS

        runner = Runner(detect=None, rig=None, interlock=None, machine=SimpleNamespace(aim=(376, 386)),
                        limits=LIMITS, writer=None, clock=lambda: 0.0, approach={"laser_pan": 8, "laser_tilt": 12})
        cmd = SimpleNamespace(phase="point", role="A")
        self.assertEqual(runner._stuck_check(cmd, (152, 81.0)), "")
        runner.machine.aim = (376, 407)          # tilt +21 commanded, spot did not move
        self.assertEqual(runner._stuck_check(cmd, (152, 81.4)), "stuck_tilt1")
        self.assertEqual(runner._approach()["laser_tilt"], STUCK_FAR_TICKS)
        runner.machine.aim = (376, 425)
        self.assertEqual(runner._stuck_check(cmd, (152, 81.6)), "stuck_tilt2")
        self.assertEqual(runner._approach()["laser_tilt"], -STUCK_BELOW_TICKS)
        runner.machine.aim = (376, 440)          # positive control: the spot followed -> not stuck
        self.assertEqual(runner._stuck_check(cmd, (152, 95.0)), "")
        self.assertEqual(runner._approach()["laser_tilt"], 12)

    def test_seeds_are_dropped_once_the_pose_has_its_own_samples(self):
        from src.control.demo_run import Learner

        pairs = [(u, v, *TRUE(u, v)) for u, v in [(160, 90), (80, 40), (240, 40), (80, 140), (240, 140)]]
        base = fit_affine_pointer(pairs, "sim")
        path = Path(tempfile.mkdtemp()) / "learned-right.json"
        learner = Learner(base, 10.0, path, seed=[(100, 60, 10.0, 400.0, 400.0)] * 3)
        for i in range(5):
            learner.add((100 + 20 * i, 80, 10.0, *TRUE(100 + 20 * i, 80)))
        self.assertEqual(len(learner.seeds), 3)
        self.assertEqual(json.loads(path.read_text())["seed_n"], 3)
        learner.add((220, 80, 10.0, *TRUE(220, 80)))
        self.assertEqual(learner.seeds, [])
        reloaded = Learner(base, 10.0, path)
        self.assertEqual((len(reloaded.seeds), len(reloaded.own)), (0, 6))


class FlickerTest(unittest.TestCase):
    def test_spot_in_a_flicker_area_is_ignored_and_elsewhere_found(self):
        import src.control.demo_run as D
        from src.control.targets import Ball
        off = np.full((180, 320, 3), 90, np.uint8)
        on = off.copy()
        on[86:89, 150:153] = (60, 60, 255)
        ball = Ball(150, 100, 15, 0.9)
        saved = list(D.FLICKER)
        try:
            D.FLICKER[:] = [(152, 88)]
            self.assertIsNone(D.measure_spot(off, on, ball))
            D.FLICKER[:] = [(254, 125)]              # positive control: flicker elsewhere
            self.assertIsNotNone(D.measure_spot(off, on, ball))
        finally:
            D.FLICKER[:] = saved

    def test_flicker_mask_finds_a_blinking_light_without_laser(self):
        from tools.grid_sweep import flicker_mask
        from tools.calib_capture import full_frame_spot
        frames = []
        for i in range(16):
            f = np.full((180, 320, 3), 90, np.uint8)
            if i % 2:
                f[124:127, 253:256] = (60, 60, 255)   # LED on in every second frame
            frames.append(f)
        it = iter(frames)
        mask = flicker_mask(lambda: next(it), full_frame_spot, pairs=8, sleep=lambda s: None)
        self.assertTrue(mask)
        self.assertLess(abs(mask[0][0] - 254) + abs(mask[0][1] - 125), 4)
