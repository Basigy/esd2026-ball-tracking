"""Check the laser bench command's OFF behavior without touching hardware."""

import unittest

from tools.laser_gpio17_bench import pulse


class FakeOutput:
    def __init__(self):
        self.states = []

    def on(self):
        self.states.append("on")

    def off(self):
        self.states.append("off")


class LaserPulseTest(unittest.TestCase):
    def test_short_pulse_ends_off(self):
        output = FakeOutput()
        pulse(output, 0.1, lambda seconds: None)
        self.assertEqual(output.states, ["off", "on", "off"])

    def test_interrupted_pulse_ends_off(self):
        output = FakeOutput()

        def interrupted(seconds):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            pulse(output, 0.1, interrupted)
        self.assertEqual(output.states, ["off", "on", "off"])
