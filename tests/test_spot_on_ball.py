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
