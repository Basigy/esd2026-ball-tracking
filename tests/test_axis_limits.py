"""Axis limit loader: envelope, unmeasured axes, tower channels, clamping."""

import json
import tempfile
import unittest
from pathlib import Path

from hw.limits import LimitError, TICK_ENVELOPE, load_axis_limits

FIXTURE = Path(__file__).parent / "fixtures" / "axis-limits-test.json"
BLANK = Path(__file__).parent / "fixtures" / "axis-limits-blank.json"


def write(data):
    handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(data, handle)
    handle.close()
    return Path(handle.name)


class AxisLimitTest(unittest.TestCase):
    def fixture(self):
        return json.loads(FIXTURE.read_text())

    def test_fixture_loads(self):
        limits = load_axis_limits(FIXTURE)
        self.assertEqual(limits["laser_pan"].channel, 0)

    def test_unmeasured_template_is_refused(self):
        with self.assertRaisesRegex(LimitError, "unmeasured"):
            load_axis_limits(BLANK)

    def test_out_of_envelope_rejected(self):
        data = self.fixture()
        data["axes"]["laser_pan"]["max_tick"] = TICK_ENVELOPE[1] + 1
        with self.assertRaisesRegex(LimitError, "envelope"):
            load_axis_limits(write(data))

    def test_wrong_tower_channel_rejected(self):
        data = self.fixture()
        data["axes"]["laser_pan"]["channel"] = 2
        with self.assertRaisesRegex(LimitError, "tower"):
            load_axis_limits(write(data))

    def test_home_outside_rejected(self):
        data = self.fixture()
        data["axes"]["head_tilt"]["home_tick"] = 340
        with self.assertRaisesRegex(LimitError, "home"):
            load_axis_limits(write(data))

    def test_shared_channel_rejected(self):
        data = self.fixture()
        data["axes"]["laser_tilt"]["channel"] = 0
        with self.assertRaisesRegex(LimitError, "share"):
            load_axis_limits(write(data))

    def test_partial_load_only_needs_requested_axes(self):
        data = self.fixture()
        data["axes"]["head_pan"]["min_tick"] = None
        limits = load_axis_limits(write(data), axes=("laser_pan", "laser_tilt"))
        self.assertEqual(set(limits), {"laser_pan", "laser_tilt"})

    def test_clamp_reports_clamping(self):
        axis = load_axis_limits(FIXTURE)["laser_pan"]
        self.assertEqual(axis.clamp(400), (350, True))
        self.assertEqual(axis.clamp(300.4), (300, False))


if __name__ == "__main__":
    unittest.main()
