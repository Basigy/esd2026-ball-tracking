"""Per-pose laser calibration: automatic OFF/ON frames at 5 laser tick points. STUDENT ONLY.

    python -m tools.calib_capture --pose center            # real, beside the rig
    python -m tools.calib_capture --pose center --dry-run  # fake bus + fake laser (camera still real)

Set up first: camera tower is driven to and held at its home pose, a matte backboard at the
ball distance, nobody in the beam path. The laser tower visits home and four
corners (+-span ticks, clamped to measured limits). At each point: laser OFF,
move, settle, OFF frame, laser ON (interlock: armed + budget + throttle),
ON frame, laser OFF. The red-rise spot (src.sensing.spot) gives one
(spot_u, spot_v, pan, tilt) pair. Unobserved spots are recorded as such and
never filled in. With >= 5 observed pairs the affine pointer is written to
configs/pointer-<pose>.json. Coordinates are the same 320-px-wide detection
image that demo_run uses.
"""

import argparse
import csv
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from hw.laser import LaserInterlock, open_laser, read_throttled
from hw.limits import DEFAULT_LIMITS_PATH, LimitError, load_axis_limits
from hw.pca9685 import PCA9685, ServoRig, open_bus
from src.sensing.calib import CalibrationError, fit_affine_pointer

LASER_AXES = ("laser_pan", "laser_tilt")
HEAD_AXES = ("head_pan", "head_tilt")
CORNERS = ((0, 0), (-1, -1), (1, -1), (-1, 1), (1, 1))


def grid(limits, span):
    pan, tilt = limits["laser_pan"], limits["laser_tilt"]
    points = []
    for dp, dt in CORNERS:
        p, _ = pan.clamp(pan.home_tick + dp * span)
        t, _ = tilt.clamp(tilt.home_tick + dt * span)
        points.append((p, t))
    return points


def calibrate(points, rig, interlock, grab, find_spot, sleep=time.sleep, settle_s=0.5, on_s=0.4, save=None):
    """Return rows (pan, tilt, spot_u, spot_v or None). Laser OFF on every exit path."""
    rows = []
    try:
        for index, (pan, tilt) in enumerate(points):
            interlock.update(False, False, False)
            rig.move({"laser_pan": pan, "laser_tilt": tilt})
            sleep(settle_s)
            off = grab()
            on_ok, reason = interlock.update(True, True, True)
            if not on_ok:
                rows.append((pan, tilt, None, None, f"laser_not_on:{reason}"))
                continue
            sleep(on_s)
            on = grab()
            interlock.update(False, False, False)
            spot = find_spot(off, on)
            if save:
                save(index, off, on)
            rows.append((pan, tilt, *(spot if spot else (None, None)), "ok" if spot else "unobserved"))
    finally:
        interlock.update(False, False, False)
    return rows


def full_frame_spot(off, on):
    from src.sensing.spot import detect_red_spot

    h, w = off.shape[:2]
    found = detect_red_spot(off, on, (0, 0, w, h))
    return (found.point.u, found.point.v) if found else None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pose", required=True, help="camera pose name, e.g. center / left / right")
    p.add_argument("--span", type=int, default=15, help="corner offset from home in ticks")
    p.add_argument("--limits", type=Path, default=DEFAULT_LIMITS_PATH)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    try:
        limits = load_axis_limits(args.limits, axes=LASER_AXES)
        # The camera must hold the same home pose that demo_run uses, or the
        # pixel->tick map is fitted for a different (sagging) view.
        head = load_axis_limits(args.limits, axes=HEAD_AXES)
    except LimitError as exc:
        sys.exit(f"Refusing to start: {exc}")

    from src.control.demo_run import LatestFrame, start_capture

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path("logs/raw") / f"calib-{args.pose}-{stamp}{'-dry' if args.dry_run else ''}"
    out.mkdir(parents=True)
    pca = PCA9685(open_bus(args.dry_run))
    rig = ServoRig(pca, {**limits, **head})
    laser = open_laser(args.dry_run)
    throttle = (lambda: 0) if args.dry_run else read_throttled
    interlock = LaserInterlock(laser, throttle_reader=throttle)
    stop, buffer = threading.Event(), LatestFrame()
    start_capture(argparse.Namespace(csi=True, video=None, video_fps=0), buffer, stop)

    def grab():
        asked = time.monotonic()
        while True:
            frame = buffer.get(timeout=2.0)
            if frame is None:
                raise RuntimeError("camera gave no frame within 2 s")
            if frame[1] > asked:
                return frame[0]

    def save(index, off, on):
        import cv2

        cv2.imwrite(str(out / f"p{index}-off.jpg"), off)
        cv2.imwrite(str(out / f"p{index}-on.jpg"), on)

    points = grid(limits, args.span)
    print(f"Points (pan, tilt ticks): {points}")
    if input("Backboard placed, beam path clear, camera at home? Type ARM to start: ").strip() != "ARM":
        sys.exit("Not armed; nothing moved.")
    try:
        pca.start()
        rig.home()  # camera tower and laser tower both to home, camera held there
        time.sleep(1.0)  # let the camera settle before the first OFF frame
        interlock.arm()
        rows = calibrate(points, rig, interlock, grab, full_frame_spot, save=save)
    finally:
        interlock.close()
        stop.set()
        try:
            rig.home()
        finally:
            rig.release()
            if hasattr(laser, "close"):
                laser.close()
    with (out / "pairs.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("pan_tick", "tilt_tick", "spot_u_px", "spot_v_px", "status"))
        writer.writerows(rows)
    observed = [(u, v, pan, tilt) for pan, tilt, u, v, status in rows if status == "ok"]
    print(f"Observed {len(observed)}/{len(rows)} spots. Log: {out}")
    if len(observed) < len(rows):
        print("Some spots were not seen (off-frame, off-board, or too faint): check p*-on.jpg; retry with a smaller --span.")
    try:
        pointer = fit_affine_pointer(observed, args.pose)
    except CalibrationError as exc:
        sys.exit(f"No pointer written: {exc}")
    target = Path("configs") / f"pointer-{args.pose}.json"
    target.write_text(json.dumps({**pointer.to_json(), "source": str(out), "fitted_at": stamp}, indent=2) + "\n")
    print(f"Pointer -> {target}: residual RMS {pointer.rms_ticks:.2f} ticks, max {pointer.max_ticks:.2f}")
    print("With exactly 5 points an affine fit leaves 2 residual degrees of freedom: check RMS < 2 ticks.")


if __name__ == "__main__":
    main()
