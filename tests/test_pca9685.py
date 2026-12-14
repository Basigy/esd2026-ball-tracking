"""PCA9685 driver and ramped servo rig on a fake bus."""

import unittest
from pathlib import Path

from hw.limits import MAX_RAMP_STEP_TICKS, PWM_FREQ_PRESCALE, TICK_ENVELOPE, load_axis_limits
from hw.pca9685 import LED0, PCA9685, PRESCALE, FakeBus, ServoRig

LIMITS = load_axis_limits(Path(__file__).parent / "fixtures" / "axis-limits-test.json")


def rig():
    bus = FakeBus()
    pca = PCA9685(bus, sleep=lambda _s: None)
    warnings = []
    return bus, pca, ServoRig(pca, LIMITS, sleep=lambda _s: None, warn=warnings.append), warnings


class Pca9685Test(unittest.TestCase):
    def test_start_turns_outputs_off_then_sets_50hz(self):
        bus, pca, _, _ = rig()
        pca.start()
        first_four = bus.writes[:4]
        self.assertTrue(all(reg == LED0 + 4 * ch + 3 and val == 0x10 for ch, (_, reg, val) in enumerate(first_four)))
        self.assertIn((0x40, PRESCALE, PWM_FREQ_PRESCALE), bus.writes)

    def test_set_ticks_rejects_outside_envelope(self):
        _, pca, _, _ = rig()
        with self.assertRaises(ValueError):
            pca.set_ticks(0, TICK_ENVELOPE[1] + 1)
        with self.assertRaises(ValueError):
            pca.set_ticks(0, TICK_ENVELOPE[0] - 1)
        with self.assertRaises(ValueError):
            pca.set_ticks(7, 300)

    def test_move_requires_known_position(self):
        _, _, servo, _ = rig()
        with self.assertRaises(RuntimeError):
            servo.move({"laser_pan": 300})

    def test_ramp_steps_never_exceed_limit_and_reach_goal(self):
        bus, _, servo, _ = rig()
        servo.home(("laser_pan",))
        bus.writes.clear()
        servo.move({"laser_pan": 340})
        ticks = [v for (_, reg, v) in bus.writes if reg == LED0 + 2]
        highs = [v for (_, reg, v) in bus.writes if reg == LED0 + 3]
        values = [lo | (hi << 8) for lo, hi in zip(ticks, highs)]
        steps = [b - a for a, b in zip([307] + values, values)]
        self.assertTrue(all(0 < s <= MAX_RAMP_STEP_TICKS for s in steps))
        self.assertEqual(bus.channel_ticks(0), 340)

    def test_out_of_limit_target_is_clamped_with_warning(self):
        bus, _, servo, warnings = rig()
        servo.home(("laser_pan",))
        self.assertEqual(servo.move({"laser_pan": 400}), {"laser_pan": 350})
        self.assertEqual(bus.channel_ticks(0), 350)
        self.assertEqual(servo.clamp_events, 1)
        self.assertTrue(warnings and "clamped" in warnings[0])

    def test_approach_overshoots_then_arrives_from_same_side(self):
        bus, _, servo, warnings = rig()
        servo.home(("laser_pan",))
        bus.writes.clear()
        servo.move({"laser_pan": 330}, approach={"laser_pan": 15})
        values = [lo | (hi << 8) for (_, r1, lo), (_, r2, hi) in zip(bus.writes[2::4], bus.writes[3::4])]
        self.assertIn(315, values)
        self.assertEqual(values[-1], 330)
        self.assertEqual(warnings, [])
        bus.writes.clear()
        servo.move({"laser_pan": 320}, approach={"laser_pan": 15})  # from above: dips to 305 first
        values = [lo | (hi << 8) for (_, r1, lo), (_, r2, hi) in zip(bus.writes[2::4], bus.writes[3::4])]
        self.assertEqual(min(values), 305)
        self.assertEqual(values[-1], 320)

    def test_approach_pre_position_stays_inside_limits(self):
        bus, _, servo, warnings = rig()
        servo.home(("laser_pan",))
        servo.move({"laser_pan": 265}, approach={"laser_pan": 30})  # 235 would be below min 260
        self.assertEqual(servo.current["laser_pan"], 265)
        self.assertEqual(warnings, [])

    def test_one_axis_at_a_time_never_moves_two_axes_in_one_step(self):
        bus, _, servo, _ = rig()
        servo.home(("laser_pan", "laser_tilt"))
        servo.one_axis_at_a_time = True
        bus.writes.clear()
        servo.move({"laser_pan": servo.current["laser_pan"] + 20, "laser_tilt": servo.current["laser_tilt"] + 20})
        channels = [reg for (_, reg, _) in bus.writes[::4]]
        first_tilt = next(i for i, c in enumerate(channels) if c != channels[0])
        self.assertTrue(all(c == channels[0] for c in channels[:first_tilt]))
        self.assertTrue(all(c == channels[first_tilt] for c in channels[first_tilt:]))

    def test_release_turns_all_channels_off(self):
        bus, _, servo, _ = rig()
        servo.home()
        servo.release()
        for ch in range(4):
            self.assertEqual(bus.registers[LED0 + 4 * ch + 3], 0x10)


if __name__ == "__main__":
    unittest.main()
