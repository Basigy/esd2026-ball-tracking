"""PCA9685 servo output with ramped moves, home, and OFF-on-exit.

All tick values pass through hw.limits (measured per-axis limits inside the
fixed envelope). Commanded ticks are commands, not measured angles.
The bus object needs write_byte_data(addr, reg, value) and
read_byte_data(addr, reg) (smbus2.SMBus on the Pi, FakeBus in tests).
"""

import time

from hw.limits import MAX_RAMP_STEP_TICKS, PWM_FREQ_PRESCALE, RAMP_STEP_INTERVAL_S, TICK_ENVELOPE

ADDRESS = 0x40
MODE1, PRESCALE, LED0 = 0x00, 0xFE, 0x06
ALL_CHANNELS = (0, 1, 2, 3)


class PCA9685:
    def __init__(self, bus, address=ADDRESS, sleep=time.sleep):
        self.bus, self.address, self.sleep = bus, address, sleep

    def write(self, register, value):
        self.bus.write_byte_data(self.address, register, value & 0xFF)

    def start(self):
        """Outputs OFF, set 50 Hz, wake with auto-increment."""
        self.all_off()
        old = self.bus.read_byte_data(self.address, MODE1)
        awake = old & 0x6F
        self.write(MODE1, awake | 0x10)  # sleep to change prescale
        self.write(PRESCALE, PWM_FREQ_PRESCALE)
        self.write(MODE1, awake)
        self.sleep(0.01)
        self.write(MODE1, awake | 0xA0)  # restart + auto-increment

    def set_ticks(self, channel, ticks):
        low, high = TICK_ENVELOPE
        if channel not in ALL_CHANNELS:
            raise ValueError(f"Channel {channel} is not wired")
        if not low <= ticks <= high:  # last line of defence; callers clamp first
            raise ValueError(f"{ticks} ticks is outside the envelope {low}..{high}")
        base = LED0 + 4 * channel
        self.write(base, 0)
        self.write(base + 1, 0)
        self.write(base + 2, ticks & 0xFF)
        self.write(base + 3, ticks >> 8)

    def off(self, channel):
        self.write(LED0 + 4 * channel + 3, 0x10)  # full OFF bit

    def all_off(self):
        for channel in ALL_CHANNELS:
            try:
                self.off(channel)
            except OSError:
                pass


class ServoRig:
    """Ramp named axes inside their measured limits."""

    def __init__(self, pca, limits, sleep=time.sleep, warn=print):
        self.pca, self.limits, self.sleep, self.warn = pca, limits, sleep, warn
        self.current = {}
        self.clamp_events = 0
        # Ramp one axis at a time to lower the peak servo current (Pi under-voltage
        # flags appeared right after laser-tower moves on 2026-12-15 01:25 and 01:27).
        self.one_axis_at_a_time = False

    def _clamp(self, axis, ticks):
        value, clamped = self.limits[axis].clamp(ticks)
        if clamped:
            self.clamp_events += 1
            self.warn(f"WARNING {axis}: {ticks} clamped to {value}")
        return value

    def home(self, axes=None):
        """Ramp to home; an axis with unknown position jumps once to home."""
        axes = tuple(axes or self.limits)
        for axis in axes:
            if axis not in self.current:
                home = self.limits[axis].home_tick
                self.pca.set_ticks(self.limits[axis].channel, home)
                self.current[axis] = home
        self.move({axis: self.limits[axis].home_tick for axis in axes})

    def move(self, targets, approach=None):
        """Ramp all given axes together; returns the clamped targets.

        approach {axis: ticks}: first ramp to target - ticks (kept inside the
        measured limits), then to the target, so the final motion always comes
        from the same side. This overcomes a binding joint and backlash.
        """
        if approach:
            pre = {}
            for axis, ticks in targets.items():
                if approach.get(axis):
                    limit = self.limits[axis]
                    pre[axis] = min(max(int(round(ticks - approach[axis])), limit.min_tick), limit.max_tick)
            if pre:
                self._ramp(pre)
        return self._ramp({axis: self._clamp(axis, ticks) for axis, ticks in targets.items()})

    def _ramp(self, goal):
        if self.one_axis_at_a_time and len(goal) > 1:
            for axis, target in goal.items():
                self._ramp_together({axis: target})
            return goal
        return self._ramp_together(goal)

    def _ramp_together(self, goal):
        unknown = [axis for axis in goal if axis not in self.current]
        if unknown:
            raise RuntimeError(f"Position unknown for {unknown}; call home() first")
        while any(self.current[axis] != goal[axis] for axis in goal):
            for axis, target in goal.items():
                delta = target - self.current[axis]
                step = max(-MAX_RAMP_STEP_TICKS, min(MAX_RAMP_STEP_TICKS, delta))
                if step:
                    self.current[axis] += step
                    self.pca.set_ticks(self.limits[axis].channel, self.current[axis])
            self.sleep(RAMP_STEP_INTERVAL_S)
        return goal

    def release(self):
        self.pca.all_off()


class FakeBus:
    """Records register writes; no hardware."""

    def __init__(self, mode1=0x11):
        self.registers = {MODE1: mode1}
        self.writes = []

    def write_byte_data(self, address, register, value):
        self.writes.append((address, register, value))
        self.registers[register] = value

    def read_byte_data(self, address, register):
        return self.registers.get(register, 0)

    def channel_ticks(self, channel):
        base = LED0 + 4 * channel
        return self.registers.get(base + 2, 0) | ((self.registers.get(base + 3, 0) & 0x0F) << 8)

    def close(self):
        pass


def open_bus(dry_run):
    if dry_run:
        return FakeBus()
    from smbus2 import SMBus

    return SMBus(1)
