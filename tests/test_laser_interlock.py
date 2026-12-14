"""Laser interlock truth table, ON budget, watchdog, throttle; fake laser only."""

import itertools
import unittest

from hw.laser import FakeLaser, LaserInterlock, read_throttled


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def make(throttled=0):
    clock, laser = Clock(), FakeLaser()
    value = {"v": throttled}
    lock = LaserInterlock(laser, clock=clock, throttle_reader=lambda: value["v"],
                          max_on_s=5.0, cooldown_s=3.0, stale_s=0.8, check_interval_s=1.0)
    return lock, laser, clock, value


class TruthTableTest(unittest.TestCase):
    def test_every_missing_condition_keeps_off_and_all_conditions_turn_on(self):
        for armed, target, workspace, arrived in itertools.product((False, True), repeat=4):
            lock, laser, _, _ = make()
            if armed:
                lock.arm()
            on, _ = lock.update(target, workspace, arrived)
            expected = armed and target and workspace and arrived
            self.assertEqual(on, expected, (armed, target, workspace, arrived))
            self.assertEqual(laser.is_on, expected)

    def test_starts_off(self):
        _, laser, _, _ = make()
        self.assertEqual(laser.states, ["off"])

    def test_target_loss_turns_off_immediately(self):
        lock, laser, clock, _ = make()
        lock.arm()
        lock.update(True, True, True)
        clock.t += 0.3
        self.assertEqual(lock.update(False, True, True), (False, "no_target"))
        self.assertFalse(laser.is_on)


class BudgetTest(unittest.TestCase):
    def test_max_on_then_cooldown_then_on_again(self):
        lock, laser, clock, _ = make()
        lock.arm()
        lock.update(True, True, True)
        clock.t += 5.0
        self.assertEqual(lock.update(True, True, True), (False, "max_on"))
        clock.t += 1.0
        self.assertEqual(lock.update(True, True, True), (False, "cooldown"))
        clock.t += 2.1
        self.assertEqual(lock.update(True, True, True), (True, "on"))

    def test_short_off_gaps_do_not_reset_budget(self):
        lock, _, clock, _ = make()
        lock.arm()
        for _ in range(3):
            lock.update(True, True, True)
            clock.t += 1.9
            lock.update(False, True, True)
            clock.t += 0.5
        # 5.7 s accumulated with 0.5 s gaps (< 3 s cooldown): still blocked
        self.assertEqual(lock.update(True, True, True), (False, "cooldown"))

    def test_watchdog_enforces_budget_without_frames(self):
        lock, laser, clock, _ = make()
        lock.arm()
        lock.update(True, True, True)
        for _ in range(12):
            clock.t += 0.5
            lock.last_ok = clock.t  # pretend frames keep confirming
            lock.watchdog()
        self.assertFalse(laser.is_on)
        self.assertEqual(lock.reason, "max_on")

    def test_watchdog_turns_off_on_stale_frame(self):
        lock, laser, clock, _ = make()
        lock.arm()
        lock.update(True, True, True)
        clock.t += 0.9
        lock.watchdog()
        self.assertFalse(laser.is_on)
        self.assertEqual(lock.reason, "stale_frame")


class ThrottleTest(unittest.TestCase):
    def test_sticky_bits_only_are_allowed(self):
        lock, _, _, _ = make(throttled=0x50000)
        lock.arm()
        self.assertEqual(lock.update(True, True, True), (True, "on"))

    def test_current_undervoltage_is_logged_but_does_not_block(self):
        lock, laser, clock, value = make()
        lock.arm()
        lock.update(True, True, True)
        value["v"] = 0x50005
        clock.t += 1.1
        self.assertEqual(lock.update(True, True, True), (True, "on"))
        self.assertEqual(lock.throttled, 0x50005)
        self.assertEqual(lock.throttle_events, 1)

    def test_soft_temperature_limit_turns_off_then_resumes_after_clear(self):
        lock, laser, clock, value = make()
        lock.arm()
        lock.update(True, True, True)
        value["v"] = 0x50008
        clock.t += 1.1
        self.assertEqual(lock.update(True, True, True), (False, "throttled"))
        self.assertTrue(lock.armed)
        self.assertFalse(laser.is_on)
        value["v"] = 0x50000
        clock.t += 0.5  # flag already clear, but no new reading yet
        self.assertEqual(lock.update(True, True, True), (False, "throttled"))
        clock.t += 0.6  # clear reading, >= THROTTLE_RESUME_S after the last bad one
        self.assertEqual(lock.update(True, True, True), (True, "on"))
        self.assertEqual(lock.throttle_events, 1)

    def test_watchdog_turns_off_on_undervoltage_while_on(self):
        lock, laser, clock, value = make()
        lock.arm()
        lock.update(True, True, True)
        value["v"] = 0x50008
        clock.t += 0.5
        lock.update(True, True, True)
        clock.t += 0.6
        lock.watchdog()
        self.assertFalse(laser.is_on)

    def test_new_target_refills_budget_only_while_off(self):
        lock, laser, clock, value = make()
        lock.arm()
        lock.update(True, True, True)
        clock.t += 4.0
        lock.new_target()  # ON: must not refill
        lock.update(True, True, True)
        self.assertGreater(lock.burn_s + (clock.t - lock.on_since), 3.9)
        lock.update(False, True, True)
        lock.new_target()
        self.assertEqual(lock.burn_s, 0.0)

    def test_reader_failure_is_a_fault(self):
        clock, laser = Clock(), FakeLaser()

        def broken():
            raise OSError("no vcgencmd")

        lock = LaserInterlock(laser, clock=clock, throttle_reader=broken)
        lock.arm()
        self.assertEqual(lock.update(True, True, True), (False, "throttled"))

    def test_parse_vcgencmd_output(self):
        class Result:
            stdout = "throttled=0x50000\n"

        self.assertEqual(read_throttled(run=lambda *a, **k: Result()), 0x50000)


class CloseTest(unittest.TestCase):
    def test_close_and_disarm_turn_off(self):
        lock, laser, _, _ = make()
        lock.arm()
        lock.update(True, True, True)
        lock.close()
        self.assertFalse(laser.is_on)
        self.assertFalse(lock.armed)


if __name__ == "__main__":
    unittest.main()
