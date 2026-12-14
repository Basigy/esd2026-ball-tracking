"""Write the L1 baseline pointer: every pixel maps to the laser home ticks (no calibration).

    python -m tools.make_baseline_pointer            # -> configs/pointer-baseline-home.json
"""

import argparse
import json
from pathlib import Path

from hw.limits import DEFAULT_LIMITS_PATH, load_axis_limits


def baseline(limits_path):
    limits = load_axis_limits(limits_path, axes=("laser_pan", "laser_tilt"))
    return {"pose": "baseline-home", "pan": [0.0, 0.0, float(limits["laser_pan"].home_tick)],
            "tilt": [0.0, 0.0, float(limits["laser_tilt"].home_tick)], "pairs": 0, "rms_ticks": 0.0,
            "max_ticks": 0.0, "valid_for": "L1 baseline only: laser stays at home"}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--limits", type=Path, default=DEFAULT_LIMITS_PATH)
    p.add_argument("--out", type=Path, default=Path("configs/pointer-baseline-home.json"))
    args = p.parse_args(argv)
    args.out.write_text(json.dumps(baseline(args.limits), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
