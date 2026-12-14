"""axis_limit_probe with scripted keys on a fake bus."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from hw.limits import TICK_ENVELOPE
from hw.pca9685 import LED0, PCA9685, FakeBus

HI = TICK_ENVELOPE[1]
LO = TICK_ENVELOPE[0]
BLANK = Path(__file__).parent / "fixtures" / "axis-limits-blank.json"
from tools.axis_limit_probe import probe


def setup():
    path = Path(tempfile.mkdtemp()) / "limits.json"
    shutil.copy(BLANK, path)
    bus = FakeBus()
    return path, bus, PCA9685(bus, sleep=lambda s: None)


class ProbeTest(unittest.TestCase):
    def test_upward_stall_records_last_ok_minus_10(self):
        path, bus, pca = setup()
        result = probe(pca, "laser_pan", 0, 307, ["+", "+", "+", "s"], path, out=lambda m: None)
        # 312, 317, 322 (stall) -> last ok 317 -> max 307
        self.assertEqual(result, ("max_tick", 307))
        entry = json.loads(path.read_text())["axes"]["laser_pan"]
        self.assertEqual((entry["channel"], entry["max_tick"]), (0, 307))
        self.assertEqual(bus.registers[LED0 + 3], 0x10)  # PWM OFF afterwards

    def test_downward_stall_records_min(self):
        path, _, pca = setup()
        result = probe(pca, "laser_tilt", 1, 307, ["-", "-", "s"], path, out=lambda m: None)
        self.assertEqual(result, ("min_tick", 312))  # 297 stall, last ok 302 -> 312

    def test_envelope_refused_and_quit_records_nothing(self):
        path, bus, pca = setup()
        messages = []
        result = probe(pca, "laser_pan", 0, HI - 5, ["+", "+", "q"], path, out=messages.append)
        self.assertIsNone(result)
        self.assertTrue(any("REFUSED" in m for m in messages))
        self.assertIsNone(json.loads(path.read_text())["axes"]["laser_pan"]["max_tick"])
        lows = [v for (_, reg, v) in bus.writes if reg == LED0 + 2]
        highs = [v for (_, reg, v) in bus.writes if reg == LED0 + 3 and v != 0x10]
        self.assertEqual(max(lo | (hi << 8) for lo, hi in zip(lows, highs)), HI)  # never beyond envelope

    def test_home_key_records_home(self):
        path, _, pca = setup()
        probe(pca, "head_tilt", 3, 290, ["-", "h", "q"], path, out=lambda m: None)
        self.assertEqual(json.loads(path.read_text())["axes"]["head_tilt"]["home_tick"], 285)

    def test_stall_without_step_records_nothing(self):
        path, _, pca = setup()
        self.assertIsNone(probe(pca, "laser_pan", 0, 307, ["s"], path, out=lambda m: None))


class MultiStepAndMiddleTest(unittest.TestCase):
    def run_keys(self, keys, start=307, axis="laser_pan", channel=0, path=None):
        path, bus, pca = setup() if path is None else (path, FakeBus(), None)
        pca = pca or PCA9685(bus, sleep=lambda s: None)
        messages = []
        result = probe(pca, axis, channel, start, keys, path, out=messages.append, sleep=lambda s: None)
        return result, messages, bus, path

    def written(self, bus):
        lows = [v for (_, reg, v) in bus.writes if reg == LED0 + 2]
        highs = [v for (_, reg, v) in bus.writes if reg == LED0 + 3 and v != 0x10]
        return [lo | (hi << 8) for lo, hi in zip(lows, highs)]

    def test_plus_four_moves_in_five_tick_steps(self):
        _, messages, bus, _ = self.run_keys(["+4", "q"])
        self.assertEqual(self.written(bus), [307, 312, 317, 322, 327])
        self.assertIn("laser_pan -> 327", messages)

    def test_stall_after_multistep_backs_off_from_last_step(self):
        result, _, _, _ = self.run_keys(["+4", "s"])
        self.assertEqual(result, ("max_tick", 312))  # stall 327, last ok 322, minus 10

    def test_multistep_stops_at_envelope(self):
        _, messages, bus, _ = self.run_keys(["+4", "q"], start=HI - 10)
        self.assertEqual(max(self.written(bus)), HI)
        self.assertTrue(any("REFUSED" in m for m in messages))

    def test_repeat_count_is_bounded(self):
        _, messages, bus, _ = self.run_keys(["+50", "q"])
        self.assertEqual(self.written(bus), [307])
        self.assertTrue(any("1..10" in m for m in messages))

    def test_middle_needs_both_limits(self):
        _, messages, _, _ = self.run_keys(["m", "q"])
        self.assertTrue(any("both" in m for m in messages))

    def test_middle_ramps_to_midpoint(self):
        path, _, pca = setup()
        probe(pca, "laser_pan", 0, 307, ["+2", "s"], path, out=lambda m: None, sleep=lambda s: None)  # max 302
        probe(pca, "laser_pan", 0, 307, ["-8", "s"], path, out=lambda m: None, sleep=lambda s: None)  # min 282
        _, messages, bus, _ = self.run_keys(["m", "h", "q"], start=307, path=path)
        values = self.written(bus)
        self.assertEqual(values[-1], 292)
        self.assertTrue(all(abs(b - a) <= 5 for a, b in zip(values, values[1:])))
        self.assertEqual(json.loads(path.read_text())["axes"]["laser_pan"]["home_tick"], 292)


class EnvelopeEdgeTest(unittest.TestCase):
    def test_e_records_current_at_envelope_without_backoff(self):
        path, _, pca = setup()
        result = probe(pca, "laser_pan", 0, HI - 20, ["+4", "e"], path, out=lambda m: None, sleep=lambda s: None)
        self.assertEqual(result, ("max_tick", HI))
        entry = json.loads(path.read_text())["axes"]["laser_pan"]
        self.assertEqual(entry["max_tick"], HI)
        self.assertIn("envelope", entry["max_source"])

    def test_e_refused_away_from_envelope(self):
        path, _, pca = setup()
        messages = []
        result = probe(pca, "laser_pan", 0, 307, ["+", "e", "q"], path, out=messages.append, sleep=lambda s: None)
        self.assertIsNone(result)
        self.assertIsNone(json.loads(path.read_text())["axes"]["laser_pan"]["max_tick"])
        self.assertTrue(any("envelope edge" in m for m in messages))

    def test_e_overwrites_an_earlier_wrong_stall_record(self):
        path, _, pca = setup()
        probe(pca, "laser_pan", 0, 307, ["+4", "+4", "s"], path, out=lambda m: None, sleep=lambda s: None)
        probe(pca, "laser_pan", 0, HI - 20, ["+4", "e"], path, out=lambda m: None, sleep=lambda s: None)
        self.assertEqual(json.loads(path.read_text())["axes"]["laser_pan"]["max_tick"], HI)


class LowerEdgeTest(unittest.TestCase):
    def test_lower_edge_reached_then_refused(self):
        path, bus, pca = setup()
        messages = []
        probe(pca, "head_tilt", 3, LO + 10, ["-4", "q"], path, out=messages.append, sleep=lambda s: None)
        lows = [v for (_, reg, v) in bus.writes if reg == LED0 + 4 * 3 + 2]
        highs = [v for (_, reg, v) in bus.writes if reg == LED0 + 4 * 3 + 3 and v != 0x10]
        self.assertEqual(min(lo | (hi << 8) for lo, hi in zip(lows, highs)), LO)
        self.assertTrue(any(f"REFUSED {LO - 5}" in m for m in messages))


class ChosenLimitTest(unittest.TestCase):
    def test_c_records_current_without_backoff(self):
        path, _, pca = setup()
        result = probe(pca, "head_pan", 2, 307, ["-4", "c"], path, out=lambda m: None, sleep=lambda s: None)
        self.assertEqual(result, ("min_tick", 287))
        entry = json.loads(path.read_text())["axes"]["head_pan"]
        self.assertEqual((entry["channel"], entry["min_tick"]), (2, 287))
        self.assertIn("choice", entry["min_source"])

    def test_c_side_follows_position_not_last_key(self):
        path, _, pca = setup()
        result = probe(pca, "head_tilt", 3, 160, ["+4", "+2", "-", "c"], path, out=lambda m: None, sleep=lambda s: None)
        self.assertEqual(result, ("max_tick", 185))

    def test_c_needs_a_direction(self):
        path, _, pca = setup()
        messages = []
        self.assertIsNone(probe(pca, "head_pan", 2, 307, ["c", "q"], path, out=messages.append))
        self.assertIsNone(json.loads(path.read_text())["axes"]["head_pan"]["min_tick"])


if __name__ == "__main__":
    unittest.main()
