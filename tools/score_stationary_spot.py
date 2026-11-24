"""Score manually annotated still frames from a stationary optical bench test."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from math import hypot, isfinite
from pathlib import Path
from statistics import fmean


FIELDS = ("trial", "frame", "ball_u_px", "ball_v_px", "ball_radius_px", "spot_u_px", "spot_v_px")


def score(path, fraction):
    if not isfinite(fraction) or not 0 < fraction <= 1:
        raise ValueError("Central fraction must be in (0, 1]")
    counts = defaultdict(Counter)
    errors = defaultdict(list)
    last_frame = {}
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("Unexpected annotation header")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Malformed annotation at line {reader.line_num}")
            trial = row["trial"].strip()
            frame = int(row["frame"])
            if not trial or frame <= last_frame.get(trial, -1):
                raise ValueError(f"Missing trial or unordered frame at line {reader.line_num}")
            last_frame[trial] = frame
            center_u, center_v, radius = (float(row[key]) for key in FIELDS[2:5])
            if not all(isfinite(v) for v in (center_u, center_v, radius)) or radius <= 0:
                raise ValueError(f"Invalid ball annotation at line {reader.line_num}")
            spot_u, spot_v = (row[key].strip() for key in FIELDS[5:])
            if not spot_u and not spot_v:
                counts[trial]["unobserved"] += 1
                continue
            if not spot_u or not spot_v:
                raise ValueError(f"Incomplete spot annotation at line {reader.line_num}")
            u, v = float(spot_u), float(spot_v)
            if not isfinite(u) or not isfinite(v):
                raise ValueError(f"Invalid spot annotation at line {reader.line_num}")
            error = hypot(u - center_u, v - center_v)
            errors[trial].append(error)
            counts[trial]["central" if error <= fraction * radius else "outside_center"] += 1
    if not counts:
        raise ValueError("No observations")
    results = {}
    for trial, count in counts.items():
        total = count.total()
        results[trial] = {
            **{key: count[key] for key in ("central", "outside_center", "unobserved")},
            "evaluated_frames": total,
            "central_fraction_all_frames": count["central"] / total,
            "observed_fraction": len(errors[trial]) / total,
            "mean_observed_error_px": fmean(errors[trial]) if errors[trial] else None,
        }
    return {"threshold_as_fraction_of_ball_radius": fraction, "trials": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path)
    parser.add_argument("--central-fraction", type=float, required=True)
    args = parser.parse_args()
    try:
        result = score(args.annotations, args.central_fraction)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Invalid annotations: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
