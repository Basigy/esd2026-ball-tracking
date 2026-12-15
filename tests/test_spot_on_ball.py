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
        hand[40:110, 30:90] = (90, 120, 200)          # hand/arm, 4 % of the frame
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
