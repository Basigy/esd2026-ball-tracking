"""Check that the short bench sequence leaves both outputs disabled."""

import unittest
from unittest.mock import patch

from tools import two_servo_bench


class TwoServoBenchTest(unittest.TestCase):
    def test_both_channels_are_disabled_after_success(self):
        calls = []

        def fake_command(tool, *args, output=False):
            calls.append((tool, args))
            return "0x00" if tool == "i2cget" else ""

        with (
            patch.object(two_servo_bench.os.path, "exists", return_value=True),
            patch.object(two_servo_bench, "command", side_effect=fake_command),
            patch.object(two_servo_bench.time, "sleep"),
            patch.object(two_servo_bench.signal, "signal"),
        ):
            two_servo_bench.run()

        off_writes = [
            ("i2cset", ("0x9", "0x10")),
            ("i2cset", ("0xd", "0x10")),
            ("i2cset", ("0x11", "0x10")),
            ("i2cset", ("0x15", "0x10")),
        ]
        self.assertEqual(calls[:4], off_writes)
        self.assertEqual(calls[-4:], off_writes)
        self.assertEqual(
            sum(1 for tool, args in calls if tool == "i2cset" and args == ("0x9", "0x10")),
            2,
        )

    def test_both_channels_are_disabled_after_write_failure(self):
        calls = []
        failed = False

        def fake_command(tool, *args, output=False):
            nonlocal failed
            calls.append((tool, args))
            if tool == "i2cget":
                return "0x00"
            if not failed and args == ("0x8", "0x33"):
                failed = True
                raise RuntimeError("simulated I²C write failure")
            return ""

        with (
            patch.object(two_servo_bench.os.path, "exists", return_value=True),
            patch.object(two_servo_bench, "command", side_effect=fake_command),
            patch.object(two_servo_bench.time, "sleep"),
            patch.object(two_servo_bench.signal, "signal"),
        ):
            with self.assertRaisesRegex(RuntimeError, "simulated"):
                two_servo_bench.run()

        self.assertEqual(calls[-4:], [
            ("i2cset", ("0x9", "0x10")),
            ("i2cset", ("0xd", "0x10")),
            ("i2cset", ("0x11", "0x10")),
            ("i2cset", ("0x15", "0x10")),
        ])


if __name__ == "__main__":
    unittest.main()
