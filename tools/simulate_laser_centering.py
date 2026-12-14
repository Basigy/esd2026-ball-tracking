"""Exercise measured-spot feedback on frozen student-annotated ball positions.

All laser geometry, depth and spot observations in this experiment are
synthetic. The CSV supplies only target positions and apparent ball sizes.
No hardware output, laser activation or real pointing accuracy is tested.
"""

from __future__ import annotations

import argparse
import csv
import json
from math import hypot
from pathlib import Path
from random import Random
from statistics import fmean, stdev

from src.sensing.calib import Point, estimate_jacobian, propose_correction

# The source H.264 labels were reviewed at 320×180; live CSI uses another mode.
WIDTH, HEIGHT = 320, 180
BASE_PULSE = 307
SEEDS = (11, 23, 37)
DEPTH_SCALES = (0.8, 1.2)
MAX_ITERATIONS = 16
GAIN = 0.65
MAX_STEP_TICKS = 12
CALIBRATION_STEP_TICKS = 8
OBSERVATION_NOISE_PX = 0.35
SYNTHETIC_PULSE_BOUNDS = (220, 395)
CONSECUTIVE_CENTER_OBSERVATIONS = 2


def targets(path: Path) -> list[tuple[Point, float]]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    result = []
    for row in rows:
        fields = [row[key].strip() for key in ("cx", "cy", "width", "height")]
        if not any(fields):
            continue  # Explicit no-ball frame; no laser target exists.
        if not all(fields):
            raise ValueError("Incomplete annotated ball position")
        center = Point(float(row["cx"]) * WIDTH, float(row["cy"]) * HEIGHT)
        radius = min(float(row["width"]) * WIDTH, float(row["height"]) * HEIGHT) / 2
        if radius <= 0:
            raise ValueError("Invalid annotated ball size")
        result.append((center, radius))
    if not result:
        raise ValueError("No annotated ball positions")
    return result


def synthetic_spot(pan: int, tilt: int, depth_scale: float) -> Point:
    """Assumed B geometry with a camera/laser offset and cross-axis coupling."""
    dp, dt = pan - BASE_PULSE, tilt - BASE_PULSE
    return Point(
        WIDTH / 2 + (18 + 2.4 * dp + 0.22 * dt) / depth_scale,
        HEIGHT / 2 + (-11 - 0.17 * dp + 2.1 * dt) / depth_scale,
    )


def observed_spot(pan: int, tilt: int, depth_scale: float, rng: Random) -> Point:
    true = synthetic_spot(pan, tilt, depth_scale)
    return Point(
        true.u + rng.gauss(0, OBSERVATION_NOISE_PX),
        true.v + rng.gauss(0, OBSERVATION_NOISE_PX),
    )


def one_run(seed: int, samples: list[tuple[Point, float]]) -> dict:
    rng = Random(seed)
    step = CALIBRATION_STEP_TICKS
    jacobian = estimate_jacobian(
        observed_spot(BASE_PULSE - step, BASE_PULSE, 1, rng),
        observed_spot(BASE_PULSE + step, BASE_PULSE, 1, rng),
        observed_spot(BASE_PULSE, BASE_PULSE - step, 1, rng),
        observed_spot(BASE_PULSE, BASE_PULSE + step, 1, rng),
        step,
    )
    baseline_errors = []
    final_errors = []
    baseline_central = final_central = converged = 0
    for depth in DEPTH_SCALES:
        for target, radius in samples:
            baseline = synthetic_spot(BASE_PULSE, BASE_PULSE, depth)
            baseline_error = hypot(target.u - baseline.u, target.v - baseline.v)
            baseline_errors.append(baseline_error)
            baseline_central += baseline_error <= 0.25 * radius
            pan = tilt = BASE_PULSE
            center_observations = 0
            for _ in range(MAX_ITERATIONS):
                measured = observed_spot(pan, tilt, depth, rng)
                if hypot(target.u - measured.u, target.v - measured.v) <= 0.25 * radius:
                    center_observations += 1
                    if center_observations >= CONSECUTIVE_CENTER_OBSERVATIONS:
                        converged += 1
                        break
                    continue
                center_observations = 0
                dp, dt = propose_correction(
                    target, measured, jacobian, gain=GAIN, max_step_ticks=MAX_STEP_TICKS
                )
                next_pan = max(SYNTHETIC_PULSE_BOUNDS[0], min(SYNTHETIC_PULSE_BOUNDS[1], round(pan + dp)))
                next_tilt = max(SYNTHETIC_PULSE_BOUNDS[0], min(SYNTHETIC_PULSE_BOUNDS[1], round(tilt + dt)))
                if (next_pan, next_tilt) == (pan, tilt):
                    break
                pan, tilt = next_pan, next_tilt
            final = synthetic_spot(pan, tilt, depth)
            final_error = hypot(target.u - final.u, target.v - final.v)
            final_errors.append(final_error)
            final_central += final_error <= 0.25 * radius
    count = len(baseline_errors)
    return {
        "seed": seed,
        "targets": count,
        "baseline_central_fraction": baseline_central / count,
        "feedback_central_fraction": final_central / count,
        "baseline_mean_error_px": fmean(baseline_errors),
        "feedback_mean_error_px": fmean(final_errors),
        "observed_convergence_fraction": converged / count,
        "estimated_jacobian_px_per_tick": vars(jacobian),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, default=Path("logs/experiments/tennis-demo-review-labels.csv"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    samples = targets(args.labels)
    runs = [one_run(seed, samples) for seed in SEEDS]
    summary = {}
    for key in (
        "baseline_central_fraction", "feedback_central_fraction",
        "baseline_mean_error_px", "feedback_mean_error_px", "observed_convergence_fraction",
    ):
        values = [run[key] for run in runs]
        summary[key] = {"mean": fmean(values), "sd": stdev(values)}
    result = {
        "status": "synthetic_only",
        "physical_hardware_measured": False,
        "labels": str(args.labels),
        "label_frame_size_px": [WIDTH, HEIGHT],
        "frozen_student_annotated_positions": len(samples),
        "synthetic_depth_scales": DEPTH_SCALES,
        "seeds": SEEDS,
        "synthetic_assumptions": {
            "geometry": "camera/laser offset and coupled pan/tilt in synthetic_spot()",
            "spot_observable_at_target_depth": True,
            "spot_noise_sd_px": OBSERVATION_NOISE_PX,
            "max_corrections": MAX_ITERATIONS,
            "consecutive_center_observations": CONSECUTIVE_CENTER_OBSERVATIONS,
            "central_threshold": "0.25 × annotated apparent ball radius",
            "pulse_bounds": SYNTHETIC_PULSE_BOUNDS,
        },
        "runs": runs,
        "summary": summary,
    }
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
