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

    def to_ticks(self, u: float, v: float, r: float | None = None) -> tuple[float, float]:
        """r (ball radius px) is accepted for interface parity and ignored here."""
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


@dataclass
class DepthPointer:
    """Affine pointer + a learned offset and a depth (parallax) term.

    The towers are separate, so the laser angle needed for a pixel changes with
    the ball's distance. The ball radius r [px] is a proxy for 1/distance, and
    the parallax angle is about proportional to 1/distance, i.e. linear in r:

        ticks = affine(u, v) + offset + k * (r - r0) + ku * (u - 160) + kv * (v - 90)

    ku/kv let many samples bend the calibration's pixel scale (the affine part
    was fitted at one depth). All terms are learned online from confirmed hits and
    observed spots near the ball (ridge regression toward
    zero, so a few samples cannot swing the aim far). r0 = ball radius at the
    calibration that produced the affine part.
    """

    base: AffinePointer
    r0: float
    offset: tuple[float, float] = (0.0, 0.0)
    k: tuple[float, float] = (0.0, 0.0)
    samples: tuple = ()
    ku: tuple[float, float] = (0.0, 0.0)
    kv: tuple[float, float] = (0.0, 0.0)

    @property
    def pose(self):
        return self.base.pose

    def to_ticks(self, u: float, v: float, r: float | None = None) -> tuple[float, float]:
        pan, tilt = self.base.to_ticks(u, v, r)
        dr = 0.0 if r is None else r - self.r0
        du, dv = u - U_CENTER, v - V_CENTER
        return (pan + self.offset[0] + self.k[0] * dr + self.ku[0] * du + self.kv[0] * dv,
                tilt + self.offset[1] + self.k[1] * dr + self.ku[1] * du + self.kv[1] * dv)

    def to_json(self) -> dict:
        return {**self.base.to_json(), "r0": self.r0, "offset": list(self.offset), "k": list(self.k),
                "ku": list(self.ku), "kv": list(self.kv), "learned_samples": [list(x) for x in self.samples]}


U_CENTER, V_CENTER = 160.0, 90.0  # 320x180 detection frame


def fit_depth_pointer(base: AffinePointer, r0: float, samples, *, ridge: float = 0.05,
                      r_scale: float = 10.0, px_scale: float = 100.0, px_ridge: float = 2.0,
                      outlier_min_ticks: float = 10.0) -> DepthPointer:
    """samples: (u, v, r, pan_hit, tilt_hit) where the laser actually hit the ball center.

    Ridge-regress the residual (hit - affine) on [1, (r - r0) / r_scale]. With no
    radius spread the depth term stays near zero and only the offset is learned.
    """
    import numpy as np

    rows = [tuple(map(float, x)) for x in samples]
    if not rows:
        return DepthPointer(base, float(r0))
    data = np.array(rows)
    if not np.isfinite(data).all():
        raise CalibrationError("Learned samples must be finite")
    pred = np.array([base.to_ticks(u, v, r) for u, v, r in data[:, :3]])
    residual = data[:, 3:5] - pred
    x = np.column_stack([np.ones(len(data)), (data[:, 2] - r0) / r_scale,
                         (data[:, 0] - U_CENTER) / px_scale, (data[:, 1] - V_CENTER) / px_scale])
    # pixel-scale terms are held back harder: they need samples spread over the frame
    penalty = np.diag([ridge, ridge, px_ridge, px_ridge])
    coeffs = np.linalg.solve(x.T @ x + penalty, x.T @ residual)
    if len(data) >= 8:
        # Robust refit: drop samples far off the fit (stuck joint, false spot), a few rounds so a
        # cluster of bad samples cannot hide behind its own pull. Rig 2026-12-15 03:16: tilt commanded
        # 386 -> 467 while the spot stayed at v=81, and those samples bent the tilt map.
        keep = np.ones(len(data), bool)
        for _ in range(4):
            err = np.hypot(*(x @ coeffs - residual).T)
            new_keep = err <= max(outlier_min_ticks, 2.5 * float(np.median(err[keep])))
            if new_keep.sum() < 5 or (new_keep == keep).all():
                break
            keep = new_keep
            coeffs = np.linalg.solve(x[keep].T @ x[keep] + penalty, x[keep].T @ residual[keep])
    offset = (float(coeffs[0, 0]), float(coeffs[0, 1]))
    k = (float(coeffs[1, 0]) / r_scale, float(coeffs[1, 1]) / r_scale)
    ku = (float(coeffs[2, 0]) / px_scale, float(coeffs[2, 1]) / px_scale)
    kv = (float(coeffs[3, 0]) / px_scale, float(coeffs[3, 1]) / px_scale)
    return DepthPointer(base, float(r0), offset, k, tuple(tuple(r) for r in rows), ku, kv)


def _quad_terms(u, v):
    import numpy as np

    x, y = (np.asarray(u, float) - U_CENTER) / 100.0, (np.asarray(v, float) - V_CENTER) / 100.0
    return np.column_stack([np.ones_like(x), x, y, x * x, x * y, y * y])


@dataclass
class FloorPointer:
    """Pixel -> laser ticks over the floor, fitted from a laser grid swept on the floor.

    A ball rests on the floor, so the floor point under it is at the ball's own
    depth: the map is queried at the ball's contact pixel (u, v + contact * r).
    This carries the parallax for every floor distance, which a single-depth
    affine pointer cannot (rig 2026-12-15: first shots missed whenever the ball
    distance differed from the calibration). Quadratic in (u, v) per axis, as
    laser markers fit a polynomial to a calibration grid.
    """

    pan: tuple
    tilt: tuple
    pose: str
    pairs: int
    rms_ticks: float
    max_ticks: float
    contact: float = 1.0
    box: tuple | None = None   # (u_min, u_max, v_min, v_max) of the grid spots

    def _quad(self, u, v):
        terms = _quad_terms([u], [v])[0]
        return float(terms @ self.pan), float(terms @ self.tilt)

    def to_ticks(self, u: float, v: float, r: float | None = None) -> tuple[float, float]:
        Point(u, v)  # finite check
        q = v + (self.contact * r if r is not None else 0.0)
        if self.box is None:
            return self._quad(u, q)
        # Outside the measured area the quadratic must not be trusted: continue it linearly from the
        # nearest edge (rig 2026-12-15 11:1x: grid spots only at v 133..178 of a table seen down to v 80).
        u0, u1, v0, v1 = self.box
        cu, cq = min(max(u, u0), u1), min(max(q, v0), v1)
        base = self._quad(cu, cq)
        if (cu, cq) == (u, q):
            return base
        h = 1.0
        du = [(a - b) / h for a, b in zip(self._quad(cu + h, cq), base)]
        dv = [(a - b) / h for a, b in zip(self._quad(cu, cq + h), base)]
        return (base[0] + du[0] * (u - cu) + dv[0] * (q - cq), base[1] + du[1] * (u - cu) + dv[1] * (q - cq))

    def to_json(self) -> dict:
        return {"kind": "floor", "pose": self.pose, "pan": list(self.pan), "tilt": list(self.tilt),
                "pairs": self.pairs, "rms_ticks": self.rms_ticks, "max_ticks": self.max_ticks,
                "contact": self.contact, "box": list(self.box) if self.box else None,
                "valid_for": "this camera pose, balls resting on the floor"}

    @classmethod
    def from_json(cls, data: dict) -> "FloorPointer":
        return cls(tuple(data["pan"]), tuple(data["tilt"]), data["pose"], int(data["pairs"]),
                   float(data["rms_ticks"]), float(data["max_ticks"]), float(data.get("contact", 1.0)),
                   tuple(data["box"]) if data.get("box") else None)


def fit_floor_pointer(pairs, pose: str, *, min_pairs: int = 12, ridge: float = 0.5,
                      outlier_min_ticks: float = 6.0) -> FloorPointer:
    """pairs: (spot_u, spot_v, pan, tilt) from the floor grid sweep. Robust ridge fit."""
    import numpy as np

    data = np.array([tuple(map(float, x)) for x in pairs])
    if len(data) < min_pairs:
        raise CalibrationError(f"Need at least {min_pairs} floor spots, got {len(data)}")
    if not np.isfinite(data).all():
        raise CalibrationError("Floor pairs must be finite")
    x = _quad_terms(data[:, 0], data[:, 1])
    y = data[:, 2:4]
    penalty = ridge * np.diag([0, 0, 0, 1, 1, 1])  # bend only as far as the data asks
    keep = np.ones(len(data), bool)
    for _ in range(4):
        coeffs = np.linalg.solve(x[keep].T @ x[keep] + penalty, x[keep].T @ y[keep])
        err = np.hypot(*(x @ coeffs - y).T)
        new_keep = err <= max(outlier_min_ticks, 3.0 * float(np.median(err[keep])))
        if new_keep.sum() < min_pairs or (new_keep == keep).all():
            break
        keep = new_keep
    err = np.hypot(*(x[keep] @ coeffs - y[keep]).T)
    kept = data[keep]
    box = (float(kept[:, 0].min()), float(kept[:, 0].max()), float(kept[:, 1].min()), float(kept[:, 1].max()))
    return FloorPointer(tuple(map(float, coeffs[:, 0])), tuple(map(float, coeffs[:, 1])), pose, int(keep.sum()),
                        float(np.sqrt(np.mean(err ** 2))), float(err.max()), box=box)


def load_pointer(data: dict):
    return FloorPointer.from_json(data) if data.get("kind") == "floor" else AffinePointer.from_json(data)


@dataclass
class LocalPointer:
    """A base pointer plus a correction learned near each hit (Gaussian-weighted in the image).

    The global depth fit moved every aim when the samples came from one area (rig 2026-12-15
    11:4x: four far-table hits shifted near-table aims by 19 ticks). Here a hit corrects only its
    neighbourhood; with no hit nearby the base pointer is used as is.
    """

    base: object
    samples: list   # (u, v, r, d_pan, d_tilt): residual of the hit against the base
    sigma_px: float = 15.0
    prior: float = 0.15   # confidence of "no correction": a hit right there corrects 1 / 1.15 of its residual
    on_floor: bool = False   # samples are spots on the floor: compare at the spot, look up at the ball's contact
    offset: tuple = (0.0, 0.0)   # shift of the whole map (floor poses), from the median residual

    @property
    def pose(self):
        return self.base.pose

    def correction(self, u, v):
        import math
        num_p = num_t = den = top = 0.0
        for su, sv, _r, dp, dt in self.samples:
            w = math.exp(-((u - su) ** 2 + (v - sv) ** 2) / (2 * self.sigma_px ** 2))
            num_p, num_t, den, top = num_p + w * dp, num_t + w * dt, den + w, max(top, w)
        if den <= 0.0:
            return 0.0, 0.0
        trust = top / (top + self.prior)   # from the nearest hit only: many far hits do not add up
        return trust * num_p / den, trust * num_t / den

    def to_ticks(self, u: float, v: float, r: float | None = None) -> tuple[float, float]:
        pan, tilt = self.base.to_ticks(u, v, r)
        q = v + (self.base.contact * r if self.on_floor and r is not None else 0.0)
        dp, dt = self.correction(u, q)
        return pan + self.offset[0] + dp, tilt + self.offset[1] + dt

    def to_json(self) -> dict:
        return {**self.base.to_json(), "local_sigma_px": self.sigma_px, "local_prior": self.prior,
                "local_n": len(self.samples), "local_offset": list(self.offset)}


FLOOR_SAMPLE_MAX_TICKS = 22.0


def fit_local_pointer(base, samples, **kw) -> LocalPointer:
    """samples: (u, v, r, pan_hit, tilt_hit). Residuals against base; a residual far off its
    neighbours (> 12 ticks from the local fit without it) is dropped as a bad hit."""
    rows = [tuple(map(float, x)) for x in samples]
    floor = isinstance(base, FloorPointer)
    kw.setdefault("on_floor", floor)
    res = []
    for u, v, r, pan, tilt in rows:
        # a spot seen on the floor tells where this aim lands on the floor: no ball-contact shift
        bp, bt = base.to_ticks(u, v, None if floor else r)
        res.append((u, v, r, pan - bp, tilt - bt))
    keep = []
    for i, s in enumerate(res):
        others = LocalPointer(base, res[:i] + res[i + 1:], **kw)
        if len(res) > 3:
            cp, ct = others.correction(s[0], s[1])
            near = sum(1 for o in res if o is not s and (o[0] - s[0]) ** 2 + (o[1] - s[1]) ** 2 < (2 * others.sigma_px) ** 2)
            if near >= 2 and max(abs(s[3] - cp), abs(s[4] - ct)) > 12.0:
                continue
        keep.append(s)
    if floor and keep:
        # Rig 2026-12-15 11:5x: all 12 demo spots sat 11-26 tilt ticks off the grid map, near and far
        # alike (a whole-map shift). Leave-one-out on them: local only 4.9 ticks, but 18.3 in the
        # other area; median shift + local 3.9 and 7.2.
        import statistics
        n = len(keep)
        shrink = 1.0 if n >= 3 else n / (n + 1.0)
        offset = (shrink * statistics.median(s[3] for s in keep), shrink * statistics.median(s[4] for s in keep))
        keep = [(u, v, r, dp - offset[0], dt - offset[1]) for u, v, r, dp, dt in keep]
        if len(keep) >= 5:
            # Rig 2026-12-15 13:3x: 5 samples learned from a stale OFF reference (nudged ball) sat 31-36
            # ticks off the map on both axes, as a cluster (so the neighbour check kept them) and drew
            # every aim near u 190 there. Real hits today: at most 17 ticks off.
            keep = [x for x in keep if max(abs(x[3]), abs(x[4])) <= FLOOR_SAMPLE_MAX_TICKS]
        return LocalPointer(base, keep, offset=offset, **kw)
    return LocalPointer(base, keep, **kw)
