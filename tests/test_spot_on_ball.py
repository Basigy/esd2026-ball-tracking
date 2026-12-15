import unittest

import numpy as np

from src.sensing.spot import detect_red_spot, detect_spot_on_ball


def scene(band=18, dot=None, red=38):
    off = np.full((180, 320, 3), 120, np.uint8)
    yy, xx = np.ogrid[:180, :320]
    ball = (xx - 100) ** 2 + (yy - 125) ** 2 <= 25 ** 2
    off[ball] = (40, 220, 210)          # BGR felt
    on = off.astype(np.int16)
    on[40:60] += band                  # light flicker band, all channels
    on[140:160] += band
    if dot is not None:
        u, v = dot
        d = (xx - u) ** 2 + (yy - v) ** 2 <= 9
        on[d, 2] += red                # faint red rise (11:3x frame: 30-43)
        on[d, 1] += 2
    return off, np.clip(on, 0, 255).astype(np.uint8)


class SpotOnBallTest(unittest.TestCase):
    def test_faint_dot_on_the_ball_is_found_through_flicker(self):
        off, on = scene(dot=(99, 148))
        found = detect_spot_on_ball(off, on, 100, 125, 25)
        self.assertIsNotNone(found)
        self.assertLess(abs(found.point.u - 99) + abs(found.point.v - 148), 2.0)

    def test_flicker_alone_is_not_a_dot(self):
        off, on = scene(dot=None)
        self.assertIsNone(detect_spot_on_ball(off, on, 100, 125, 25))

    def test_dimmer_dot_found_only_by_the_ball_pass(self):
        off, on = scene(dot=(100, 120), red=20)   # under the frame-wide 25 threshold
        self.assertIsNone(detect_red_spot(off, on, (36, 61, 165, 180)))   # positive control
        self.assertIsNotNone(detect_spot_on_ball(off, on, 100, 125, 25))


if __name__ == "__main__":
    unittest.main()


class SceneChangeTest(unittest.TestCase):
    def test_hand_is_a_scene_change_but_a_rolled_ball_is_not(self):
        from src.control.demo_run import scene_changed
        from src.control.targets import Ball
        off = np.full((180, 320, 3), 150, np.uint8)
        yy, xx = np.ogrid[:180, :320]
        off[(xx - 100) ** 2 + (yy - 120) ** 2 <= 400] = (40, 220, 210)
        rolled = np.full((180, 320, 3), 150, np.uint8)
        rolled[(xx - 160) ** 2 + (yy - 120) ** 2 <= 400] = (40, 220, 210)
        balls = [Ball(160, 120, 20, 0.9), Ball(100, 120, 20, 0.9)]
        self.assertFalse(scene_changed(off, rolled, balls))
        hand = rolled.copy()
        hand[90:150, 120:145] = (90, 120, 200)        # hand/arm reaching the ball (within 2 r)
        self.assertTrue(scene_changed(off, hand, balls))   # positive control

    def test_person_in_view_keeps_the_laser_off(self):
        import tests.test_scenarios_sim as T
        _, trace, _, rows = T.Session().run([(150, 110, 18)], seconds=8, dwell=6.0, person=True)
        self.assertTrue(any("person_in_view" in r["event"] for r in rows))
        self.assertFalse(any(on for _, _, _, on, _ in trace))


    def test_positive_control_without_a_person_the_laser_turns_on(self):
        import tests.test_scenarios_sim as T
        _, trace, _, rows = T.Session().run([(150, 110, 18)], seconds=8, dwell=6.0)
        self.assertTrue(any(on for _, _, _, on, _ in trace))


class PoseFlickerTest(unittest.TestCase):
    def test_known_reflection_is_ignored_only_in_its_pose(self):
        import json
        import tempfile
        from pathlib import Path
        import src.control.demo_run as D
        from src.control.targets import Ball
        off = np.full((180, 320, 3), 90, np.uint8)
        on = off.copy()
        on[45:48, 85:88] = (60, 60, 255)
        ball = Ball(90, 70, 24, 0.9)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "flicker-spots.json"
            path.write_text(json.dumps({"left": [[86, 46.5]]}))
            saved = D.POSE_FLICKER[0], D.POSE_NOW[0]
            try:
                D.POSE_FLICKER[0] = path
                D.POSE_NOW[0] = "left"
                self.assertIsNone(D.measure_spot(off, on, ball))
                D.POSE_NOW[0] = "center"                     # positive control: other pose
                self.assertIsNotNone(D.measure_spot(off, on, ball))
            finally:
                D.POSE_FLICKER[0], D.POSE_NOW[0] = saved


class LaserReassertTest(unittest.TestCase):
    def test_pin_dropped_while_on_is_set_again_and_off_stays_off(self):
        from hw.laser import FakeLaser, LaserInterlock
        t = [0.0]
        laser = FakeLaser()
        lock = LaserInterlock(laser, clock=lambda: t[0], throttle_reader=lambda: 0)
        lock.arm()
        self.assertTrue(lock.update(True, True, True)[0])
        laser.is_on = False                       # brown-out / another process dropped the pin
        t[0] += 0.1
        lock.update(True, True, True)
        self.assertTrue(laser.is_on)              # re-asserted
        t[0] += 0.1
        lock.update(False, True, True)
        self.assertFalse(laser.is_on)             # positive control: OFF decisions still win


class PersonPathTest(unittest.TestCase):
    def test_person_behind_the_ball_blocks_and_one_off_to_the_side_does_not(self):
        from src.control.demo_run import person_in_path
        from src.control.targets import Ball
        ball = Ball(122, 92, 12.7, 0.9)
        self.assertTrue(person_in_path([72, 31, 101, 59, 0.47], ball))    # rig 13:1x, seated behind
        self.assertFalse(person_in_path([250, 20, 300, 120, 0.8], ball))  # far right side
        self.assertTrue(person_in_path([110, 60, 160, 170, 0.8], ball))   # hand/arm at the ball


class SceneChangeWindowTest(unittest.TestCase):
    def test_motion_far_from_the_ball_is_not_a_scene_change(self):
        from src.control.demo_run import scene_changed
        from src.control.targets import Ball
        off = np.full((180, 320, 3), 150, np.uint8)
        on = off.copy()
        on[10:60, 250:310] = (40, 60, 200)        # someone moving far from the ball
        ball = Ball(100, 120, 15, 0.9)
        self.assertFalse(scene_changed(off, on, [ball]))
        on[80:120, 60:100] = (40, 60, 200)        # positive control: a hand near the ball
        self.assertTrue(scene_changed(off, on, [ball]))


class FalseClusterTest(unittest.TestCase):
    def test_a_cluster_far_off_the_floor_map_is_dropped(self):
        import json
        from pathlib import Path
        from src.sensing import calib
        here = Path(__file__).parent / "data"
        base = calib.FloorPointer.from_json(json.loads((here / "floor-center-1215.json").read_text()))
        base.contact = 0.0
        good = [tuple(s) for s in json.loads((here / "learned-center-1215-good.json").read_text())]
        bad = [(188.8, 105.2, 16.5, 391.5, 387.6), (191.5, 105.8, 16.0, 392.0, 386.7),
               (189.6, 106.0, 16.0, 392.9, 385.7), (195.0, 101.0, 16.0, 393.5, 384.6),
               (193.2, 106.5, 16.7, 394.0, 385.4)]              # rig 050914, stale OFF reference
        with_bad = calib.fit_local_pointer(base, good + bad).to_ticks(190, 95, 14)
        clean = calib.fit_local_pointer(base, good).to_ticks(190, 95, 14)
        self.assertLess(max(abs(a - b) for a, b in zip(with_bad, clean)), 3.0)
        calib.FLOOR_SAMPLE_MAX_TICKS, saved = 1e9, calib.FLOOR_SAMPLE_MAX_TICKS
        try:   # positive control: without the bound the cluster pulls the aim by > 15 ticks
            pulled = calib.fit_local_pointer(base, good + bad).to_ticks(190, 95, 14)
        finally:
            calib.FLOOR_SAMPLE_MAX_TICKS = saved
        self.assertGreater(max(abs(a - b) for a, b in zip(pulled, clean)), 15.0)


class SceneChangeBackgroundTest(unittest.TestCase):
    def test_people_moving_behind_the_table_do_not_block_the_spot_check(self):
        from src.control.demo_run import scene_changed
        from src.control.targets import Ball
        off = np.full((180, 320, 3), 150, np.uint8)
        on = off.copy()
        on[33:57, 14:90] = (40, 60, 200)          # rig 13:4x: people behind the table
        for ball in (Ball(40.4, 111.3, 23.0, 0.9), Ball(147.0, 96.5, 14.4, 0.9)):   # L3 A and B
            self.assertFalse(scene_changed(off, on, [ball]))
        on[100:140, 100:135] = (40, 60, 200)      # positive control: a hand reaching B
        self.assertTrue(scene_changed(off, on, [Ball(147.0, 96.5, 14.4, 0.9)]))


class HiresSpotTest(unittest.TestCase):
    """Scenario 7 (--hires-spot): a far dot of a few camera px vanishes at 320x180."""

    def _frames(self):
        import cv2
        off = np.full((720, 1280, 3), 200, np.uint8)
        cv2.circle(off, (600, 340), 32, (40, 220, 210), -1)        # far ball, r 8 detection px
        on = off.copy()
        on[343:346, 612:615] = (60, 90, 255)                        # 3x3 camera-px red dot at the ball edge
        small = lambda img: cv2.resize(img, (320, 180), interpolation=cv2.INTER_AREA)  # noqa: E731
        return off, on, small(off), small(on)

    def test_dot_found_at_camera_size(self):
        from src.control.demo_run import measure_spot_hires
        from src.control.targets import Ball
        off, on, _, _ = self._frames()
        spot = measure_spot_hires(off, on, Ball(150, 85, 8, 0.9))
        self.assertIsNotNone(spot)
        self.assertLess(abs(spot[0] - 613 / 4) + abs(spot[1] - 344 / 4), 1.5)

    def test_positive_control_the_detection_size_misses_it(self):
        from src.control.demo_run import measure_spot
        from src.control.targets import Ball
        _, _, off, on = self._frames()
        self.assertIsNone(measure_spot(off, on, Ball(150, 85, 8, 0.9)))


class PersistentViewTest(unittest.TestCase):
    """Student 14:2x: the page stays open; a run's frames reach it through a file, waiting screen between."""

    def test_run_frames_reach_the_page_server_and_idle_after(self):
        import socket
        import tempfile
        import time
        from pathlib import Path
        from src.control.live_view import LiveView
        path = tempfile.mkdtemp() + "/live.jpg"
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        page = LiveView(port, frame_file=path)
        try:
            self.assertFalse(page.shared)
            run = LiveView(port, frame_file=path)            # the demo run: port taken -> shared
            self.assertTrue(run.shared)
            run.start()
            run.publish(np.full((180, 320, 3), 90, np.uint8), {"status": "x"})
            for _ in range(100):
                if Path(path).exists():
                    break
                time.sleep(0.02)
            t = [0.0]
            page.serve_file(clock=lambda: t[0], once=True)
            frame = page._jpeg
            self.assertTrue(frame and frame[:2] == b"\xff\xd8")   # a JPEG from the run
            t[0] = 10.0
            page.serve_file(clock=lambda: t[0], once=True)
            self.assertIsNot(page._jpeg, frame)                     # positive control: idle screen later
        finally:
            page.close()


class SpotTooFarTest(unittest.TestCase):
    def test_rig_cases(self):
        from src.control.demo_run import spot_too_far
        from src.control.targets import Ball
        self.assertTrue(spot_too_far((201.2, 65.7), Ball(170.1, 98.7, 13.4, 0.9)))    # 14:3x static reflection
        self.assertTrue(spot_too_far((130.2, 43.4), Ball(72.6, 103.2, 25.5, 0.9)))    # 13:5x left reflection
        self.assertFalse(spot_too_far((156.6, 82.4), Ball(140.9, 80.5, 7.2, 0.9)))    # far ball first shot, real
        self.assertFalse(spot_too_far((178.5, 100.1), Ball(170.1, 98.6, 13.4, 0.9)))  # real 0.63 r miss


class PalmTest(unittest.TestCase):
    """--palm (student 15:5x): a ball held up on a hand. Off by default: nothing changes."""

    def setUp(self):
        import src.control.demo_run as D
        self.D = D
        self._saved = D.PALM[0]

    def tearDown(self):
        self.D.PALM[0] = self._saved

    def test_off_by_default_no_lift(self):
        from src.control.targets import Ball
        self.assertFalse(self.D.PALM[0])
        self.assertEqual(self.D.palm_lift(Ball(181.8, 32.4, 16.2, 0.9)), 0.0)

    def test_held_ball_lifted_table_balls_not(self):
        from src.control.targets import Ball
        self.D.PALM[0] = True
        self.assertGreater(self.D.palm_lift(Ball(181.8, 32.4, 16.2, 0.9)), 60)    # rig 08:37 held ball
        for b in (Ball(170.1, 98.7, 13.4, 0.9), Ball(93.0, 108.1, 17.5, 0.9), Ball(127.4, 88.3, 10.6, 0.9),
                  Ball(57.6, 110.2, 14.7, 0.9), Ball(141.0, 81.0, 7.2, 0.9)):     # today's table balls
            self.assertEqual(self.D.palm_lift(b), 0.0, b)
        self.assertEqual(self.D.palm_lift(Ball(181.8, 32.4, 16.2, 0.9), pose="left"), 0.0)   # center only

    def test_palm_ticks_aims_under_the_ball_then_up(self):
        from types import SimpleNamespace
        from src.control.targets import Ball
        calls = []
        pointer = SimpleNamespace(pose="center", to_ticks=lambda u, v, r: calls.append((u, v)) or (300.0, 300.0 + v))
        self.D.PALM[0] = True
        ball = Ball(181.8, 32.4, 16.2, 0.9)
        lift = self.D.palm_lift(ball)
        pan, tilt = self.D.palm_ticks(pointer, ball)
        self.assertAlmostEqual(calls[-1][1], 32.4 + lift)
        self.assertAlmostEqual(tilt, 300.0 + 32.4 + lift - self.D.PALM_TICKS_PER_PX * lift)
        table = Ball(170.1, 98.7, 13.4, 0.9)
        self.assertEqual(self.D.palm_ticks(pointer, table), (300.0, 300.0 + 98.7))   # table ball: as before

    def test_machine_without_hook_is_unchanged(self):
        from src.control.demo_machine import DemoMachine, MachineConfig
        self.assertIsNone(DemoMachine(MachineConfig(sequence=("A",)), None, lambda a: True).ball_ticks)


class PalmFixTest(unittest.TestCase):
    """Rig 16:0x: refines chased a static spot (pan +53) and that offset carried to the table ball."""

    def setUp(self):
        import src.control.demo_run as D
        self.D = D
        self._saved = D.PALM[0]
        D.PALM[0] = True

    def tearDown(self):
        self.D.PALM[0] = self._saved

    def _machine(self, palm):
        from src.control.demo_machine import DemoMachine, MachineConfig
        pointer = type("P", (), {"pose": "center", "to_ticks": lambda self, u, v, r: (500.0 - u, 400.0 - v)})()
        m = DemoMachine(MachineConfig(sequence=("A",)), pointer, lambda a: True)
        if palm:
            m.ball_ticks = self.D.palm_ticks
            m.same_kind = lambda a, b: self.D.palm_same_kind(a, b)
        return m

    def test_offset_from_a_held_ball_is_dropped_on_the_table(self):
        from src.control.targets import Ball
        held, table = Ball(134.3, 66.0, 15.3, 0.9), Ball(153.3, 105.6, 16.5, 0.9)
        self.assertGreater(self.D.palm_lift(held), 0)
        self.assertEqual(self.D.palm_lift(table), 0)
        for palm, expect_offset in ((True, False), (False, True)):   # without the hook: as before (control)
            m = self._machine(palm)
            m.aimed_ball = held
            m.aim = tuple(a + d for a, d in zip(m._ticks(held), (53.0, 0.0)))   # the refines' +53 pan
            m._track_aim(table, held)
            self.assertEqual(m._offset_for(table) != (0.0, 0.0), expect_offset)
            self.assertEqual(m._offset_for(held), m.track_offset)            # same kind keeps it

    def test_held_ball_far_off_gets_small_servo_steps_not_a_refine(self):
        from types import SimpleNamespace
        from src.control.targets import Ball
        from src.control.demo_run import Runner
        from tests.test_demo_run import LIMITS
        D = self.D
        moved = []
        machine = SimpleNamespace(aim=(380.0, 320.0), config=SimpleNamespace(refine_max=8),
                                  pointer=SimpleNamespace(pose="center", to_ticks=lambda u, v, r: (500 - u, 400 - v)),
                                  servo=lambda a: moved.append(a) or a)
        runner = Runner(detect=None, rig=SimpleNamespace(move=lambda *a, **k: None), interlock=None, machine=machine,
                        limits=LIMITS, writer=None, clock=lambda: 0.0)
        cmd = SimpleNamespace(phase="point", role="A", ball=Ball(141.8, 59.3, 14.9, 0.9))
        event, big = runner._servo_step(cmd, (177.0, 61.1), True)          # rig 31.8 s: 35 px right
        self.assertFalse(big)
        self.assertTrue(event.startswith("servo("), event)
        self.assertLessEqual(abs(moved[0][0] - 380.0), D.SERVO_MAX_TICKS)
        D.PALM[0] = False                                                   # control: table rule -> refine
        moved.clear()
        event, big = runner._servo_step(cmd, (177.0, 61.1), True)
        self.assertTrue(big)
