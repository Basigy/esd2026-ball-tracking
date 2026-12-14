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


# ---------------------------------------------------------------------------
# Pixel -> laser tick pointer (per camera pose, fixed target depth)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AffinePointer:
    """laser ticks = A @ [u, v, 1]; fitted from observed spot pixels.

    Valid only for the camera pose and target depth it was measured at
    (the two towers are separated, so parallax changes with depth).
    """

    pan: tuple[float, float, float]
    tilt: tuple[float, float, float]
    pose: str
    pairs: int
    rms_ticks: float
    max_ticks: float

    def to_ticks(self, u: float, v: float) -> tuple[float, float]:
        Point(u, v)  # finite check
        a, b, c = self.pan
        d, e, f = self.tilt
        return a * u + b * v + c, d * u + e * v + f

    def to_json(self) -> dict:
        return {"pose": self.pose, "pan": list(self.pan), "tilt": list(self.tilt), "pairs": self.pairs,
                "rms_ticks": self.rms_ticks, "max_ticks": self.max_ticks,
                "valid_for": "this camera pose and target depth only"}

    @classmethod
    def from_json(cls, data: dict) -> "AffinePointer":
        return cls(tuple(data["pan"]), tuple(data["tilt"]), data["pose"], int(data["pairs"]),
                   float(data["rms_ticks"]), float(data["max_ticks"]))


def fit_affine_pointer(pairs, pose: str, *, min_pairs: int = 5, min_spread_px: float = 10.0) -> AffinePointer:
    """Least-squares fit from (spot_u, spot_v, pan_tick, tilt_tick) pairs.

    Spots that were not observed must be left out by the caller (never filled in).
    """
    import numpy as np

    rows = [tuple(map(float, pair)) for pair in pairs]
    if len(rows) < min_pairs:
        raise CalibrationError(f"Need at least {min_pairs} observed spot pairs, got {len(rows)}")
    data = np.array(rows)
    if not np.isfinite(data).all():
        raise CalibrationError("Calibration pairs must be finite")
    design = np.column_stack([data[:, 0], data[:, 1], np.ones(len(data))])
    centered = data[:, :2] - data[:, :2].mean(axis=0)
    singular = np.linalg.svd(centered, compute_uv=False)
    if singular[-1] / np.sqrt(len(data)) < min_spread_px:
        raise CalibrationError("Spot pixels are (nearly) collinear; spread the calibration points")
    coeffs, *_ = np.linalg.lstsq(design, data[:, 2:4], rcond=None)
    residual = design @ coeffs - data[:, 2:4]
    norms = np.hypot(residual[:, 0], residual[:, 1])
    return AffinePointer(tuple(coeffs[:, 0]), tuple(coeffs[:, 1]), pose, len(data),
                         float(np.sqrt(np.mean(norms ** 2))), float(norms.max()))
