"""Measure movement of stationary reference marks in manually annotated video frames."""

import argparse
from collections import defaultdict
import csv
import json
from math import hypot, isfinite
from pathlib import Path


MARK_COUNT = 3
FIELDS = ("trial", "frame", "mark", "u_px", "v_px")


def read_annotations(path):
    trials = defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError(f"Expected columns: {', '.join(FIELDS)}")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Invalid annotation at line {reader.line_num}")
            trial, mark = row["trial"].strip(), row["mark"].strip()
            frame_id = int(row["frame"])
            if not trial or not mark or frame_id < 0:
                raise ValueError(f"Invalid trial, frame or mark at line {reader.line_num}")
            frame = trials[trial].setdefault(frame_id, {})
            if mark in frame:
                raise ValueError(f"Duplicate mark at line {reader.line_num}")
            u, v = row["u_px"].strip(), row["v_px"].strip()
            if not u and not v:
                frame[mark] = None
                continue
            point = float(u), float(v)
            if not all(isfinite(value) for value in point):
                raise ValueError(f"Non-finite coordinate at line {reader.line_num}")
            frame[mark] = point
    if not trials:
        raise ValueError("No trials")
    return trials


def measure(path):
    results = {}
    for trial, frames in read_annotations(path).items():
        first = min(frames)
        reference = frames[first]
        if len(frames) < 2 or len(reference) != MARK_COUNT or None in reference.values():
            raise ValueError(f"Trial {trial}: need three visible reference marks and a later frame")
        shifts = []
        for tick in sorted(frames):
            if tick == first:
                continue
            frame = frames[tick]
            if frame.keys() != reference.keys():
                raise ValueError(f"Trial {trial}, frame {tick}: include every mark, with blanks if unseen")
            if None in frame.values():
                continue
            largest = max(hypot(point[0] - reference[mark][0], point[1] - reference[mark][1])
                          for mark, point in frame.items())
            shifts.append((tick, largest))
        assessed = len(frames) - 1
        results[trial] = {
            "reference_frame": first,
            "evaluated_frames": assessed,
            "all_marks_visible_frames": len(shifts),
            "all_marks_visible_fraction": len(shifts) / assessed,
            "peak_frame_shift_px": max((shift for _, shift in shifts), default=None),
            "last_frame_shift_px": shifts[-1][1] if shifts and shifts[-1][0] == max(frames) else None,
        }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(measure(args.annotations), indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Invalid annotations: {exc}\n")


if __name__ == "__main__":
    main()
