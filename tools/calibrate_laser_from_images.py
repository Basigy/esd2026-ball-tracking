"""Compute image-space laser axis response from five OFF/ON photo pairs.

Expected names in --images:
  center-off.jpg, center-on.jpg,
  pan-minus-off.jpg, pan-minus-on.jpg, pan-plus-off.jpg, pan-plus-on.jpg,
  tilt-minus-off.jpg, tilt-minus-on.jpg, tilt-plus-off.jpg, tilt-plus-on.jpg.

The camera must stay fixed, and the servo pulse difference from center must
equal --step-ticks on the relevant axis. This tool never drives hardware.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2

from src.sensing.calib import CalibrationError, Point, estimate_jacobian
from src.sensing.spot import detect_red_spot

POSITIONS = ("center", "pan-minus", "pan-plus", "tilt-minus", "tilt-plus")


def calibrate_images(images: Path, step_ticks: float, roi: tuple[int, int, int, int]) -> dict:
    observations = {}
    frame_size = None
    for name in POSITIONS:
        off_path = images / f"{name}-off.jpg"
        on_path = images / f"{name}-on.jpg"
        if not off_path.is_file() or not on_path.is_file():
            raise CalibrationError(f"Missing or unreadable OFF/ON pair: {name}")
        off = cv2.imread(str(off_path))
        on = cv2.imread(str(on_path))
        if off is None or on is None:
            raise CalibrationError(f"Missing or unreadable OFF/ON pair: {name}")
        size = [off.shape[1], off.shape[0]]
        if frame_size is not None and size != frame_size:
            raise CalibrationError("Calibration frames have different sizes")
        frame_size = size
        found = detect_red_spot(off, on, roi)
        if found is None:
            raise CalibrationError(f"No unique red spot at {name}")
        observations[name] = {
            "u_px": found.point.u, "v_px": found.point.v,
            "area_px": found.area_px, "red_rise_sum": found.red_rise_sum,
        }
    points = {name: Point(
        observations[name]["u_px"], observations[name]["v_px"]
    ) for name in POSITIONS}
    j = estimate_jacobian(
        points["pan-minus"], points["pan-plus"],
        points["tilt-minus"], points["tilt-plus"], step_ticks,
    )
    return {
        "status": "optical_calibration_only",
        "hardware_command_executed": False,
        "frame_size_px": frame_size,
        "roi_xyxy_px": roi,
        "step_ticks": step_ticks,
        "positions": observations,
        "jacobian_px_per_tick": vars(j),
        "determinant": j.determinant,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--step-ticks", type=float, required=True)
    parser.add_argument("--roi", type=int, nargs=4, metavar=("X1", "Y1", "X2", "Y2"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = calibrate_images(args.images, args.step_ticks, tuple(args.roi))
    except (CalibrationError, ValueError) as exc:
        parser.exit(1, f"Calibration failed: {exc}\n")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
