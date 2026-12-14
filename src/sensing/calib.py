"""Image-space laser centering math, without hardware commands.

Coordinates are image pixels (u right, v down). Servo inputs are PCA9685
pulse ticks, not measured angles. This module only proposes corrections from
an *observed* laser spot; it cannot claim that a commanded point was reached.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot, isfinite


class CalibrationError(ValueError):
    """Missing or unusable optical calibration measurement."""


@dataclass(frozen=True)
class Point:
    u: float
    v: float

    def __post_init__(self) -> None:
        if not all(isfinite(value) for value in (self.u, self.v)):
            raise CalibrationError("Image point must contain finite pixel coordinates")


@dataclass(frozen=True)
class Jacobian:
    du_dpan: float
    du_dtilt: float
    dv_dpan: float
    dv_dtilt: float

    @property
    def determinant(self) -> float:
        return self.du_dpan * self.dv_dtilt - self.du_dtilt * self.dv_dpan


def estimate_jacobian(
    pan_minus: Point | None,
    pan_plus: Point | None,
    tilt_minus: Point | None,
    tilt_plus: Point | None,
    step_ticks: float,
    *,
    min_axis_shift_px: float = 1.0,
    min_axis_separation: float = 0.15,
) -> Jacobian:
    """Estimate image movement per tick from four measured spot positions.

    Each pair is measured at base pulse ±step_ticks while the other axis stays
    fixed. The thresholds are exploratory quality gates, not servo limits.
    """
    if any(point is None for point in (pan_minus, pan_plus, tilt_minus, tilt_plus)):
        raise CalibrationError("Laser spot was not observed at every calibration point")
    if not isfinite(step_ticks) or step_ticks <= 0:
        raise CalibrationError("Calibration pulse step must be positive and finite")
    if not 0 <= min_axis_separation <= 1 or min_axis_shift_px <= 0:
        raise CalibrationError("Invalid calibration quality threshold")
    pan_du = pan_plus.u - pan_minus.u
    pan_dv = pan_plus.v - pan_minus.v
    tilt_du = tilt_plus.u - tilt_minus.u
    tilt_dv = tilt_plus.v - tilt_minus.v
    pan_norm = hypot(pan_du, pan_dv)
    tilt_norm = hypot(tilt_du, tilt_dv)
    if min(pan_norm, tilt_norm) < min_axis_shift_px:
        raise CalibrationError("Servo step did not move the observed spot enough")
    j = Jacobian(
        pan_du / (2 * step_ticks),
        tilt_du / (2 * step_ticks),
        pan_dv / (2 * step_ticks),
        tilt_dv / (2 * step_ticks),
    )
    separation = abs(pan_du * tilt_dv - tilt_du * pan_dv) / (pan_norm * tilt_norm)
    if separation < min_axis_separation:
        raise CalibrationError("Pan and tilt image responses are nearly parallel")
    return j


def propose_correction(
    target: Point,
    spot: Point | None,
    jacobian: Jacobian,
    *,
    gain: float,
    max_step_ticks: float,
) -> tuple[float, float]:
    """Return a bounded pan/tilt pulse change toward the target image point."""
    if spot is None:
        raise CalibrationError("No observed spot; do not issue a laser correction")
    if not 0 < gain <= 1 or not isfinite(gain):
        raise CalibrationError("Gain must be finite and in (0, 1]")
    if not isfinite(max_step_ticks) or max_step_ticks <= 0:
        raise CalibrationError("Maximum pulse step must be positive and finite")
    det = jacobian.determinant
    if not isfinite(det) or abs(det) < 1e-9:
        raise CalibrationError("Unusable laser response matrix")
    du, dv = target.u - spot.u, target.v - spot.v
    pan = gain * (jacobian.dv_dtilt * du - jacobian.du_dtilt * dv) / det
    tilt = gain * (-jacobian.dv_dpan * du + jacobian.du_dpan * dv) / det
    if not all(isfinite(value) for value in (pan, tilt)):
        raise CalibrationError("Nonfinite laser correction")
    scale = min(1.0, max_step_ticks / max(abs(pan), abs(tilt), 1e-12))
    return pan * scale, tilt * scale
