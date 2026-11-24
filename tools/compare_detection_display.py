"""Compare display rules on saved detector results; no live input or device output."""

import argparse
from collections import Counter, defaultdict
import json
from math import isfinite
from pathlib import Path

from tools.check_continuous_preview import center, outcome, read_rows


POLICIES = {"single": (0.25, 1), "two_consecutive": (0.25, 2), "higher_score": (0.85, 1)}
ISOLATED_FALSE_TICKS = (5, 11, 17)


def evaluate(rows, truth, min_score, confirmations, injected_ticks=()):
    by_condition = defaultdict(Counter)
    streak = 0
    return_start = first_return_hit = None
    for tick, (row, label) in enumerate(zip(rows, truth, strict=True)):
        if int(row["tick"]) != tick or int(label["tick"]) != tick:
            raise ValueError(f"Unmatched frame {tick}")
        point = center(row, "yolo")
        confidence = float(row["yolo_conf"]) if point is not None else 0.0
        if point is not None and not all(isfinite(value) for value in (*point, confidence)):
            raise ValueError(f"Non-finite candidate at frame {tick}")
        if tick in injected_ticks:
            if point is not None or label["condition"] != "empty":
                raise ValueError(f"Injection must be in a previously clear empty frame: {tick}")
            point, confidence = (155.0, 92.0), 0.9
        candidate = point if confidence >= min_score else None
        streak = streak + 1 if candidate is not None else 0
        shown = candidate if streak >= confirmations else None
        result = outcome(shown, label)
        by_condition[label["condition"]][result] += 1
        if label["condition"] == "return":
            if return_start is None:
                return_start = tick
            if result == "hit" and first_return_hit is None:
                first_return_hit = tick
    if return_start is None:
        raise ValueError("Input is missing an annotated return segment")
    return {
        "by_condition": by_condition,
        "return_first_correct_display_delay_frames": (
            first_return_hit - return_start if first_return_hit is not None else None
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detections", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    args = parser.parse_args()
    rows, truth = read_rows(args.detections), read_rows(args.labels)
    result = {"frames": len(rows), "policies_score_and_count": POLICIES,
              "injected_empty_ticks": ISOLATED_FALSE_TICKS}
    for name, injected in (("original", ()), ("single_spike_control", ISOLATED_FALSE_TICKS)):
        result[name] = {policy: evaluate(rows, truth, *settings, injected_ticks=injected)
                        for policy, settings in POLICIES.items()}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
