"""Unconfigured optical-rig limits. No hardware output is implemented here.

The upstream starter had example limits. They are deliberately not adopted as
measured limits for this rig. A future approved hardware plan must populate
per-axis values from the real mechanism before an output driver is added.
"""

AXES = ("head_pan", "head_tilt", "laser_pan", "laser_tilt")
AXIS_LIMITS_DEG = {axis: None for axis in AXES}

# Unloaded bench exploration only. Pulse ticks at a nominal 50 Hz; these are
# not calibrated angular limits for the assembled optical rig.
BENCH_PULSE_TICKS = (307, 297, 317, 307)
BENCH_HOLD_SECONDS = 0.25


def require_configured_limits():
    """Prevent callers from treating the template as a configured device."""
    raise RuntimeError(
        "Hardware limits are unconfigured; measure the rig and approve limits first."
    )
