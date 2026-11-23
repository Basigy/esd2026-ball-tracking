"""Compare logged detector positions with an offline video's known labels."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from math import hypot
from pathlib import Path


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def center(row, prefix):
    u, v = row[f"{prefix}_u_px"], row[f"{prefix}_v_px"]
    if row[f"{prefix}_detected"] == "1":
        return float(u), float(v)
    if u or v:
        raise ValueError(f"Stale coordinates in {prefix} at frame {row['tick']}")
    return None


def outcome(point, label):
    if label["present"] == "0":
        return "false_positive" if point is not None else "clear"
    if point is None:
        return "miss"
    dx = point[0] - float(label["u_px"])
    dy = point[1] - float(label["v_px"])
    return "hit" if hypot(dx, dy) <= max(4, 0.25 * float(label["diameter_px"])) else "wrong_location"


def verify(truth, reference, native):
    by_condition = defaultdict(lambda: defaultdict(Counter))
    count = 0
    shifts = []
    for tick, (label, ref_row, native_row) in enumerate(zip(truth, reference, native, strict=True)):
        if {int(row["tick"]) for row in (label, ref_row, native_row)} != {tick}:
            raise ValueError(f"Frame ordering differs at tick {tick}")
        ref = center(ref_row, "yolo")
        candidate = center(native_row, "yolo")
        hsv = center(native_row, "hsv")
        if (ref is None) != (candidate is None):
            raise ValueError(f"YOLO presence differs at tick {tick}")
        if ref is not None:
            shift = hypot(ref[0] - candidate[0], ref[1] - candidate[1])
            if shift > 1:
                raise ValueError(f"YOLO center shift {shift:.3f} px at tick {tick}")
            shifts.append(shift)
        condition = label["condition"]
        by_condition[condition]["native_ncnn"][outcome(candidate, label)] += 1
        by_condition[condition]["hsv"][outcome(hsv, label)] += 1
        count += 1
    if not shifts or count == len(shifts):
        raise ValueError("The comparison must exercise both positive and negative predictions")
    return {"frames": count, "detections_compared": len(shifts), "max_center_shift_px": max(shifts),
            "by_condition": by_condition}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("truth", type=Path)
    parser.add_argument("ultralytics_csv", type=Path)
    parser.add_argument("native_csv", type=Path)
    args = parser.parse_args()
    try:
        result = verify(read_rows(args.truth), read_rows(args.ultralytics_csv), read_rows(args.native_csv))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Continuous preview failed: {exc}\n")
    print(json.dumps(result, indent=2))
