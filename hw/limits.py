"""Every hardware limit constant of the rig lives in this file (AGENTS.md 3-2).

Two layers:
  * Fixed outer envelope below (constants). Changing any of them needs an
    approved plan.
  * Per-axis tick limits measured on the real towers by tools/axis_limit_probe.py
    and stored as data in configs/axis-limits.json. load_axis_limits() rejects
    any measured value outside the outer envelope and refuses unmeasured axes.

Servo values are PCA9685 pulse ticks at a nominal 50 Hz (4096 ticks / 20 ms),
not measured angles. Degree limits stay unconfigured.
"""

import json
from dataclasses import dataclass
from pathlib import Path

AXES = ("head_pan", "head_tilt", "laser_pan", "laser_tilt")
AXIS_LIMITS_DEG = {axis: None for axis in AXES}

# Channels allowed per tower (student field check 2026-12-14 21:24).
TOWER_CHANNELS = {"head": (2, 3), "laser": (0, 1)}

PWM_FREQ_PRESCALE = 0x79  # nominal 50.03 Hz with the 25 MHz oscillator
# Outer pulse envelope: about 0.5 ms .. 2.7 ms at 50 Hz.
# Upper edge widened from 410 (2.0 ms) on 2026-12-14 22:58 by student approval: laser_pan
# front is near 400 ticks. Lower edge widened from 205 (1.0 ms) on 2026-12-14 23:53 by student
# approval: the camera tilt (CH3) still looked at the floor at 205. Upper edge widened
# again from 492 to 512 (2.5 ms) on 2026-12-15 00:06 by student approval: camera pan (CH2)
# moves past 492. Upper edge widened slightly again to 532 (about 2.6 ms, beyond the
# common spec edge) on 2026-12-15 00:12 by student request for camera pan range; watch for stalls.
# Widened again to 552 (about 2.7 ms) on 2026-12-15 00:17 by student request (camera pan left of front).
TICK_ENVELOPE = (102, 552)
MAX_RAMP_STEP_TICKS = 5
RAMP_STEP_INTERVAL_S = 0.02

# Probe tool: step size and back-off from the last good tick before a stall.
PROBE_STEP_TICKS = 5
PROBE_BACKOFF_TICKS = 10

# Laser (GPIO17 direct drive, current unmeasured): software mitigation.
LASER_GPIO_BCM = 17
LASER_MAX_ON_S = 10.0  # student 2026-12-15 03:04: 5 -> 10 s for the demo hold; GPIO17 current still to be measured
LASER_COOLDOWN_S = 3.0
LASER_STALE_FRAME_S = 0.8  # watchdog: no fresh confirming frame -> OFF
THROTTLE_CHECK_INTERVAL_S = 1.0
THROTTLE_NOW_MASK = 0xF  # under-voltage / capped / throttled / soft-temp *now*
# Bits that turn the laser OFF. Under-voltage / capped / throttled now (0x1, 0x2, 0x4) are
# only logged: student decision 2026-12-15 02:2x ("저전압이어도 레이저 허용"), after the
# PCA9685 wiring was confirmed (VCC 3.3 V, servo power separate, no Pi 5 V on the servo side)
# and two L2 runs never lit because the flag stayed set 6-12 s. Soft temperature limit
# (0x8) and a failed vcgencmd read still turn it OFF.
THROTTLE_BLOCK_MASK = 0x8
# After a current throttle flag the laser stays OFF until the flag has been clear
# this long; then it may turn ON again without re-arming. Student request
# 2026-12-15 01:28 ("레이저가 꺼지면 다시 켜"): no spare Pi adapter exists.
THROTTLE_RESUME_S = 1.0

DEFAULT_LIMITS_PATH = Path(__file__).resolve().parents[1] / "configs" / "axis-limits.json"

# Unloaded bench exploration only (tools/two_servo_bench.py).
BENCH_PULSE_TICKS = (307, 297, 317, 307)
BENCH_HOLD_SECONDS = 0.25


class LimitError(ValueError):
    """Missing, unmeasured, or out-of-envelope axis limit."""


@dataclass(frozen=True)
class AxisLimit:
    axis: str
    channel: int
    min_tick: int
    max_tick: int
    home_tick: int

    def clamp(self, ticks: float) -> tuple[int, bool]:
        """Return (clamped integer ticks, whether clamping happened)."""
        value = int(round(ticks))
        clamped = min(max(value, self.min_tick), self.max_tick)
        return clamped, clamped != value

    def contains(self, ticks: float) -> bool:
        return self.min_tick <= ticks <= self.max_tick


def tower_of(axis: str) -> str:
    return axis.split("_", 1)[0]


def validate_axis(axis: str, entry: dict) -> AxisLimit:
    if axis not in AXES:
        raise LimitError(f"Unknown axis {axis!r}")
    fields = ("channel", "min_tick", "max_tick", "home_tick")
    missing = [name for name in fields if entry.get(name) is None]
    if missing:
        raise LimitError(f"{axis}: unmeasured {', '.join(missing)}; run tools/axis_limit_probe.py")
    channel, low, high, home = (entry[name] for name in fields)
    if not all(isinstance(value, int) and not isinstance(value, bool) for value in (channel, low, high, home)):
        raise LimitError(f"{axis}: limits must be integers")
    if channel not in TOWER_CHANNELS[tower_of(axis)]:
        raise LimitError(f"{axis}: channel {channel} is not on the {tower_of(axis)} tower")
    lo_env, hi_env = TICK_ENVELOPE
    if not lo_env <= low < high <= hi_env:
        raise LimitError(f"{axis}: {low}..{high} is outside the envelope {lo_env}..{hi_env}")
    if not low <= home <= high:
        raise LimitError(f"{axis}: home {home} is outside {low}..{high}")
    return AxisLimit(axis, channel, low, high, home)


def load_axis_limits(path: Path = DEFAULT_LIMITS_PATH, axes=AXES) -> dict[str, AxisLimit]:
    """Load measured limits for the requested axes; refuse anything unusable."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    entries = data.get("axes", {})
    limits = {axis: validate_axis(axis, entries.get(axis, {})) for axis in axes}
    channels = [limit.channel for limit in limits.values()]
    if len(set(channels)) != len(channels):
        raise LimitError("Two axes share one PCA9685 channel")
    return limits


def require_configured_limits():
    """Degree limits are not measured; only tick limits exist."""
    raise RuntimeError(
        "Hardware limits are unconfigured; measure the rig and approve limits first."
    )
