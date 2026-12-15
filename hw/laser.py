"""Laser interlock: default OFF, ON only when every condition holds.

ON requires: human armed + confirmed target + aim inside measured limits +
servos arrived + ON budget left + no current throttle/under-voltage flag +
fresh confirming frame (watchdog). Any exception or exit turns it OFF.

GPIO17 drive current is unmeasured, so ON time is budgeted: at most
LASER_MAX_ON_S of accumulated ON time; the budget resets only after the laser
has stayed OFF for LASER_COOLDOWN_S. The agent never runs this on hardware.
"""

import subprocess
import threading
import time

from hw.limits import (
    LASER_COOLDOWN_S,
    LASER_GPIO_BCM,
    LASER_MAX_ON_S,
    LASER_STALE_FRAME_S,
    THROTTLE_CHECK_INTERVAL_S,
    THROTTLE_BLOCK_MASK,
    THROTTLE_NOW_MASK,
    THROTTLE_RESUME_S,
)


def read_throttled(run=subprocess.run):
    """Return the integer from `vcgencmd get_throttled` (read-only)."""
    out = run(["vcgencmd", "get_throttled"], check=True, capture_output=True, text=True, timeout=2).stdout
    return int(out.strip().split("=", 1)[1], 16)


class LaserInterlock:
    def __init__(self, output, clock=time.monotonic, throttle_reader=read_throttled,
                 max_on_s=LASER_MAX_ON_S, cooldown_s=LASER_COOLDOWN_S,
                 stale_s=LASER_STALE_FRAME_S, check_interval_s=THROTTLE_CHECK_INTERVAL_S):
        self.output, self.clock, self.read_throttled = output, clock, throttle_reader
        self.max_on_s, self.cooldown_s, self.stale_s = max_on_s, cooldown_s, stale_s
        self.check_interval_s = check_interval_s
        self.lock = threading.RLock()
        self.armed = False
        self.on = False
        self.reason = "start"
        self.burn_s = 0.0
        self.on_since = None
        self.off_since = clock()
        self.last_ok = None
        self.next_check = 0.0
        self.throttled = None
        self.last_bad = None
        self.last_flag = None
        self.throttle_events = 0
        self.output.off()

    # -- human controls -------------------------------------------------
    def arm(self):
        with self.lock:
            self.armed = True

    def new_target(self):
        """Refill the ON budget when the next target starts while the laser is OFF.

        Student decision 2026-12-15 02:3x: the 5 s ON budget is per target, so
        L3's ball B is not left dark by A's burn. Continuous ON stays <= 5 s.
        """
        with self.lock:
            if not self.on:
                self.burn_s = 0.0

    def disarm(self, reason="disarmed"):
        with self.lock:
            self.armed = False
            self._set(False, reason)

    # -- internals ------------------------------------------------------
    def _set(self, on, reason):
        now = self.clock()
        if on and not self.on:
            if self.off_since is not None and now - self.off_since >= self.cooldown_s:
                self.burn_s = 0.0
            self.on_since = now
            self.output.on()
        elif not on and self.on:
            self.burn_s += now - self.on_since
            self.on_since = None
            self.off_since = now
            self.output.off()
        elif not on:
            self.output.off()  # idempotent OFF
        else:
            # Idempotent ON while the interlock keeps the laser ON: re-asserts the pin if a brown-out
            # or another process dropped it (rig 2026-12-15 13:0x: ON commanded 13 frames, no dot,
            # throttled=0x50005). Never a new ON decision: only repeats the current one.
            self.output.on()
        self.on = on
        self.reason = reason
        return on

    def _burn(self, now):
        return self.burn_s + (now - self.on_since if self.on else 0.0)

    def _throttle_ok(self, now):
        """False while a blocking flag (THROTTLE_BLOCK_MASK) is set or the read failed,
        and for THROTTLE_RESUME_S after it clears. Other current flags are counted only."""
        if now >= self.next_check or self.throttled is None:
            self.next_check = now + self.check_interval_s
            try:
                self.throttled = self.read_throttled()
            except Exception:
                self.throttled = -1
            if self.throttled & THROTTLE_NOW_MASK:
                if self.last_flag is None or now - self.last_flag >= self.check_interval_s * 1.5:
                    self.throttle_events += 1
                self.last_flag = now
            if self.throttled < 0 or self.throttled & THROTTLE_BLOCK_MASK:
                self.last_bad = now
        if self.throttled < 0 or self.throttled & THROTTLE_BLOCK_MASK:
            return False
        return self.last_bad is None or now - self.last_bad >= THROTTLE_RESUME_S

    def _budget_block(self, now):
        if self.on:
            return "max_on" if self._burn(now) >= self.max_on_s else None
        if now - self.off_since >= self.cooldown_s:
            self.burn_s = 0.0  # stayed OFF long enough: budget refilled
            return None
        return "cooldown" if self.burn_s >= self.max_on_s else None

    # -- per-frame decision ---------------------------------------------
    def update(self, target_ok, in_workspace, arrived):
        """Decide ON/OFF from the latest frame; returns (on, reason)."""
        with self.lock:
            now = self.clock()
            if not self._throttle_ok(now):
                return self._set(False, "throttled"), self.reason  # stays armed; resumes when clear
            for ok, reason in ((self.armed, "disarmed"), (target_ok, "no_target"),
                               (in_workspace, "outside_workspace"), (arrived, "moving")):
                if not ok:
                    return self._set(False, reason), self.reason
            blocked = self._budget_block(now)
            if blocked:
                return self._set(False, blocked), self.reason
            self.last_ok = now
            return self._set(True, "on"), self.reason

    def watchdog(self):
        """Independent of the vision loop: budget, stale frames, throttle."""
        with self.lock:
            if not self.on:
                return
            now = self.clock()
            if self.last_ok is None or now - self.last_ok > self.stale_s:
                self._set(False, "stale_frame")
            elif self._budget_block(now):
                self._set(False, "max_on")
            elif not self._throttle_ok(now):
                self._set(False, "throttled")

    def close(self):
        with self.lock:
            self.armed = False
            self._set(False, "closed")


class Watchdog(threading.Thread):
    def __init__(self, interlock, period_s=0.05):
        super().__init__(daemon=True)
        self.interlock, self.period_s = interlock, period_s
        self.stop_event = threading.Event()

    def run(self):
        while not self.stop_event.wait(self.period_s):
            self.interlock.watchdog()

    def stop(self):
        self.stop_event.set()
        self.join(timeout=1)


class FakeLaser:
    def __init__(self):
        self.states = []
        self.is_on = False

    def on(self):
        self.is_on = True
        self.states.append("on")

    def off(self):
        self.is_on = False
        self.states.append("off")

    def close(self):
        self.off()


def open_laser(dry_run):
    if dry_run:
        return FakeLaser()
    from gpiozero import DigitalOutputDevice

    return DigitalOutputDevice(LASER_GPIO_BCM, active_high=True, initial_value=False)
