"""Simulate position settling of one generic camera mount axis on a bench."""

import argparse
import csv
import json
from pathlib import Path
from random import Random
from statistics import fmean, stdev


DT = 0.01
STEP_START = 0.5
DISTURBANCE_START = 3.0
DISTURBANCE_END = 3.3
GOAL = 8.0
TOLERANCE = 0.4
TRIALS = ((27, -0.2, 0.85, 2.2), (41, 0.0, 1.0, 2.5), (73, 0.2, 1.15, 2.8))
CONTROLLERS = {"P": (16.0, 0.0, 0.0), "PID": (16.0, 4.0, 5.0), "PD": (16.0, 0.0, 5.0)}


def simulate(trial, gains, disturbance=12.0):
    seed, angle, inertia, damping = trial
    rng = Random(seed)
    velocity = integral = 0.0
    last_measurement = angle
    kp, ki, kd = gains
    rows = []
    for tick in range(601):
        t = tick * DT
        reference = GOAL if t >= STEP_START else 0.0
        measured = angle + rng.gauss(0.0, 0.03)
        error = reference - measured
        integral = max(-2.0, min(2.0, integral + error * DT))
        derivative = (measured - last_measurement) / DT if tick else 0.0
        last_measurement = measured
        command = max(-160.0, min(160.0, kp * error + ki * integral - kd * derivative))
        external = disturbance if DISTURBANCE_START <= t < DISTURBANCE_END else 0.0
        rows.append((tick, t, reference, angle, measured, command, external))
        velocity += DT * (command + external - damping * velocity) / inertia
        angle += DT * velocity
    return rows


def settling(rows, start, end):
    window = [(t, angle) for _, t, _, angle, *_ in rows if start <= t < end]
    last_outside = max((i for i, (_, angle) in enumerate(window) if abs(angle - GOAL) > TOLERANCE), default=-1)
    return window[last_outside + 1][0] - start if last_outside + 1 < len(window) else None


def measure(rows):
    step_angles = [angle for _, t, _, angle, *_ in rows if STEP_START <= t < DISTURBANCE_START]
    disturbed_angles = [angle for _, t, _, angle, *_ in rows if DISTURBANCE_START <= t < 6.0]
    return {
        "overshoot_deg": max(0.0, max(step_angles) - GOAL),
        "step_settling_s": settling(rows, STEP_START, DISTURBANCE_START),
        "post_disturbance_peak_error_deg": max(abs(angle - GOAL) for angle in disturbed_angles),
        "post_disturbance_settling_s": settling(rows, DISTURBANCE_END, 6.0),
    }


def aggregate(results):
    summary = {}
    for metric in results[0]:
        values = [trial[metric] for trial in results if trial[metric] is not None]
        summary[metric] = {"measured": len(values), "trials": len(results),
                           "mean": fmean(values) if values else None,
                           "sd": stdev(values) if len(values) > 1 else None}
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    results = {}
    for name, gains in CONTROLLERS.items():
        results[name] = []
        for trial in TRIALS:
            rows = simulate(trial, gains)
            with (args.out / f"{name}-{trial[0]}.csv").open("w", newline="") as stream:
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(("tick", "t_s", "reference_deg", "angle_deg", "observed_deg",
                                 "abstract_command", "external_disturbance"))
                writer.writerows(rows)
            results[name].append(measure(rows))

    trial = TRIALS[1]
    quiet = simulate(trial, CONTROLLERS["PID"], disturbance=0.0)
    strong = simulate(trial, CONTROLLERS["PID"], disturbance=48.0)
    assert quiet[300] == strong[300][:6] + (0.0,)
    assert measure(strong)["post_disturbance_peak_error_deg"] > measure(quiet)["post_disturbance_peak_error_deg"]
    assert all(angle == trial[1] for _, _, _, angle, *_ in simulate(trial, (0, 0, 0), disturbance=0))
    result = {
        "model": "assumed one-axis camera support with angular position feedback",
        "dt_s": DT, "reference_step_deg": GOAL, "settling_band_deg": TOLERANCE,
        "gains": CONTROLLERS,
        "trial_inputs": [dict(seed=s, initial_deg=x, inertia=i, damping=d) for s, x, i, d in TRIALS],
        "trial_metrics": results, "summary": {name: aggregate(metrics) for name, metrics in results.items()},
        "controls": "strong disturbance versus quiet, plus zero feedback/zero disturbance",
        "physical_hardware_measured": False,
    }
    (args.out / "results.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
