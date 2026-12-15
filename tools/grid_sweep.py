"""Floor grid sweep: the laser visits a grid of aims on the floor and the camera records where each spot
lands, giving a pixel->tick map that already contains the parallax for every floor distance.
STUDENT starts it, beside the rig; no ball is needed (remove balls and cables from the floor).

    python -m tools.grid_sweep --pose center                    # type ARM once, ~1-2 min
    python -m tools.grid_sweep --pose left --head-pan 532
    python -m tools.grid_sweep --pose center --dry-run          # fake PCA9685 + fake laser, camera real

Idea taken from laser-turret / laser-marker calibration (grid of points, lookup map, polynomial fit).
Each point: laser OFF -> move (approach from one side) -> settle -> OFF frame -> short ON pulse ->
ON frame -> OFF, through LaserInterlock. Only floor pixels (v >= --v-min) are aimed at.
Writes configs/floor-<pose>.json, which demo_run uses as the base pointer of that pose.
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
from src.sensing.calib import AffinePointer, CalibrationError, fit_affine_pointer, fit_floor_pointer
from tools.auto_aim import APPROACH, AimError, Aimer

LASER_AXES = ("laser_pan", "laser_tilt")
HEAD_AXES = ("head_pan", "head_tilt")
BORDER_PX = 8


def make_grid(pointer, limits, *, cols=8, rows=5, u_margin=20, v_min=100, v_max=170):
    """Tick aims covering the floor part of the image, in serpentine order (short moves)."""
    corners = [pointer.to_ticks(u, v) for u in (u_margin, 320 - u_margin) for v in (v_min, v_max)]
    pans = [c[0] for c in corners]
    tilts = [c[1] for c in corners]
    lo_p, hi_p = max(min(pans), limits["laser_pan"].min_tick), min(max(pans), limits["laser_pan"].max_tick)
    lo_t, hi_t = max(min(tilts), limits["laser_tilt"].min_tick), min(max(tilts), limits["laser_tilt"].max_tick)
    grid = []
    for j in range(rows):
        tilt = lo_t + (hi_t - lo_t) * j / max(1, rows - 1)
        row = [lo_p + (hi_p - lo_p) * i / max(1, cols - 1) for i in range(cols)]
        if j % 2:
            row.reverse()
        grid += [(round(p), round(tilt)) for p in row]
    return grid


FLICKER_PX = 15


def flicker_mask(grab, find_spot, pairs=8, sleep=time.sleep):
    """Spots found between two laser-OFF frames are scene flicker (LEDs, screens), not the laser.

    Rig 2026-12-15 10:16 dry run (fake laser): 7 of 40 'spots' at about (254, 125).
    """
    mask = []
    for _ in range(pairs):
        a = grab()
        sleep(0.2)
        b = grab()
        spot = find_spot(a, b)
        if spot is not None:
            mask.append((float(spot[0]), float(spot[1])))
    return mask


def masked(spot, mask):
    return any((spot[0] - u) ** 2 + (spot[1] - v) ** 2 <= FLICKER_PX ** 2 for u, v in mask)


def drop_repeats(pairs, px=6.0, ticks=12.0):
    """Drop spots seen at (nearly) the same pixel for clearly different aims: scene flicker, not the laser.

    Rig 2026-12-15 10:23: 5 'spots' at about (188, 25) for aims up to 80 ticks apart.
    """
    bad = set()
    for i, a in enumerate(pairs):
        for j, b in enumerate(pairs[:i]):
            if (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 <= px * px and \
                    (a[2] - b[2]) ** 2 + (a[3] - b[3]) ** 2 > ticks * ticks:
                bad.update((i, j))
    return [p for k, p in enumerate(pairs) if k not in bad]


def two_pass(aimer, first_grid, limits, *, cols, rows, v_min, v_max, log=print, mask=()):
    """Coarse grid from the old pointer, then a grid placed by an affine fit of what pass 1 saw."""
    pairs = drop_repeats(sweep(aimer, first_grid, log=log, mask=mask))
    if len(pairs) >= 5:
        try:
            rough = fit_affine_pointer(pairs, "pass1", min_pairs=5, min_spread_px=5.0)
            second = make_grid(rough, limits, cols=cols, rows=rows, v_min=v_min, v_max=v_max)
            log(f"pass 2: {len(second)} aims placed from {len(pairs)} pass-1 spots")
            pairs = drop_repeats(pairs + sweep(aimer, second, log=log, mask=mask))
        except CalibrationError as exc:
            log(f"pass 2 skipped: {exc}")
    return pairs


def sweep(aimer, grid, log=print, mask=()):
    """Visit every aim; returns the observed (spot_u, spot_v, pan, tilt) pairs (unobserved left out)."""
    pairs = []
    for i, (pan, tilt) in enumerate(grid):
        aimer.go(pan, tilt, approach=APPROACH)
        spot = aimer.pulse("grid")
        if spot is not None and masked((spot.u, spot.v), mask):
            log(f"[{i + 1}/{len(grid)}] spot at ({spot.u:.0f}, {spot.v:.0f}) is in a flicker area: ignored")
            continue
        if spot is not None and BORDER_PX <= spot.u <= 320 - BORDER_PX and BORDER_PX <= spot.v <= 180 - BORDER_PX:
            pairs.append((spot.u, spot.v, *aimer.pos))
        log(f"[{i + 1}/{len(grid)}] ticks ({pan}, {tilt}) -> "
            f"{'(%.0f, %.0f)' % (spot.u, spot.v) if spot is not None else 'not seen'}")
    return pairs


def start_pointer(pose, head_pan, center_head_pan):
    """Rough pixel->tick guess to place the grid: the center pointer, shifted by the camera turn."""
    data = json.loads(Path("configs/pointer-center.json").read_text(encoding="utf-8"))
    base = AffinePointer.from_json(data)
    d = 0 if head_pan is None else head_pan - (data.get("head") or {}).get("head_pan", center_head_pan)
    return AffinePointer(base.pan[:2] + (base.pan[2] + d,), base.tilt, pose, base.pairs, base.rms_ticks,
                         base.max_ticks)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pose", default="center")
    p.add_argument("--head-pan", type=int, default=None, help="camera pan ticks for this pose (default: home)")
    p.add_argument("--cols", type=int, default=8)
    p.add_argument("--rows", type=int, default=5)
    p.add_argument("--v-min", type=float, default=105.0, help="aim only at pixels below this row (floor)")
    p.add_argument("--v-max", type=float, default=172.0)
    p.add_argument("--limits", type=Path, default=DEFAULT_LIMITS_PATH)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    try:
        limits = load_axis_limits(args.limits, axes=LASER_AXES)
        head = load_axis_limits(args.limits, axes=HEAD_AXES)
    except LimitError as exc:
        sys.exit(f"Refusing to start: {exc}")

    from src.control.demo_run import LatestFrame, start_capture
    from tools.calib_capture import full_frame_spot

    pointer = start_pointer(args.pose, args.head_pan, head["head_pan"].home_tick)
    grid = make_grid(pointer, limits, cols=args.cols, rows=args.rows, v_min=args.v_min, v_max=args.v_max)
    print(f"{len(grid)} floor aims, laser pulses <= 0.4 s each toward the floor in front of the camera.")
    if not args.dry_run and input("Floor clear (no balls/cables), beam path clear of people? Type ARM: ").strip() != "ARM":
        sys.exit("Not armed; nothing moved.")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path("logs/raw") / f"grid-{args.pose}-{stamp}{'-dry' if args.dry_run else ''}"
    out.mkdir(parents=True)
    pca = PCA9685(open_bus(args.dry_run))
    rig = ServoRig(pca, {**limits, **head})
    rig.one_axis_at_a_time = True  # lower peak servo current (Pi under-voltage)
    laser = open_laser(args.dry_run)
    interlock = LaserInterlock(laser, throttle_reader=(lambda: 0) if args.dry_run else read_throttled)
    stop, buffer = threading.Event(), LatestFrame()
    capture = start_capture(argparse.Namespace(csi=True, video=None, video_fps=0), buffer, stop)

    def grab():
        asked = time.monotonic()
        while True:
            frame = buffer.get(timeout=3.0)
            if frame is None:
                raise AimError("camera gave no frame within 3 s")
            if frame[1] > asked:
                return frame[0]

    stream = (out / "grid.csv").open("w", newline="")
    writer = csv.writer(stream)
    writer.writerow(("t", "phase", "pan_tick", "tilt_tick", "spot_u_px", "spot_v_px", "throttled"))
    t0 = time.monotonic()

    def record(phase, pan, tilt, spot):
        writer.writerow((f"{time.monotonic() - t0:.3f}", phase, pan, tilt,
                         f"{spot[0]:.1f}" if spot else "", f"{spot[1]:.1f}" if spot else "",
                         "" if interlock.throttled is None else hex(interlock.throttled)))
        stream.flush()

    aimer = Aimer(rig, interlock, grab, full_frame_spot, record=record)
    result = {"pose": args.pose, "started": stamp, "dry_run": args.dry_run, "grid": grid}
    code = 0
    try:
        pca.start()
        rig.home()
        held = {"head_pan": head["head_pan"].home_tick, "head_tilt": head["head_tilt"].home_tick}
        if args.head_pan is not None:
            held["head_pan"] = rig.move({"head_pan": args.head_pan})["head_pan"]
        result["head"] = held
        time.sleep(1.5)  # camera settles at its pose
        mask = flicker_mask(grab, full_frame_spot)
        result["flicker"] = mask
        if mask:
            print(f"Scene flicker (no laser) at {[(round(u), round(v)) for u, v in mask]}: spots there are ignored")
        interlock.arm()
        pairs = two_pass(aimer, grid, limits, cols=args.cols, rows=args.rows, v_min=args.v_min,
                         v_max=args.v_max, mask=mask)
        result.update(pairs=pairs, observed=len(pairs), pulses=aimer.pulses)
        floor = fit_floor_pointer(pairs, args.pose)
        target = Path("configs") / f"floor-{args.pose}.json"
        target.write_text(json.dumps({**floor.to_json(), "approach": APPROACH, "head": held, "source": str(out),
                                      "fitted_at": stamp}, indent=2) + "\n")
        result["floor"] = floor.to_json()
        learned = Path("configs") / f"learned-{args.pose}.json"
        if learned.exists():   # its corrections are relative to the old map
            learned.rename(out / f"learned-{args.pose}-before.json")
            print(f"Moved {learned} to {out} (learned against the previous map)")
        print(f"FLOOR MAP: {len(pairs)}/{len(grid)} spots seen, kept {floor.pairs}, RMS {floor.rms_ticks:.2f} ticks "
              f"-> {target}")
    except (AimError, CalibrationError) as exc:
        result["error"] = str(exc)
        print(f"GRID FAILED: {exc}")
        code = 1
    except KeyboardInterrupt:
        result["error"] = "interrupted"
        code = 130
    finally:
        interlock.close()
        stop.set()
        capture.join(timeout=3.0)
        if aimer.last_frames is not None:
            import cv2

            cv2.imwrite(str(out / "last-off.jpg"), aimer.last_frames[0])
            cv2.imwrite(str(out / "last-on.jpg"), aimer.last_frames[1])
        try:
            rig.home()
        finally:
            rig.release()
            if hasattr(laser, "close"):
                laser.close()
            stream.close()
            (out / "result.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
            print(f"Laser OFF, towers home, PWM OFF. Log: {out}")
    sys.exit(code)


if __name__ == "__main__":
    main()
