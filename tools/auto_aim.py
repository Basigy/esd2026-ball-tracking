"""Automatic laser calibration + closed-loop aim at the ball YOLO sees. STUDENT starts it, beside the rig.

    python -m tools.auto_aim --pose center              # real: type ARM once, then fully automatic
    python -m tools.auto_aim --pose center --dry-run    # fake PCA9685 bus + fake laser (camera real)

Steps (no further key presses):
  1. both towers ramp home; the camera tower is held there
  2. YOLO finds the ball (median of 3 frames, laser OFF)
  3. find the spot: short laser pulses at home, then on a spiral inside a
     restricted window (tilt only up to --tilt-up ticks above home, pan +-
     --pan-span) until the spot appears in the camera image
  4. response: pulses at pan +-d and tilt +-d give the image Jacobian
  5. converge: move (laser OFF) by the Jacobian correction, pulse, measure,
     repeat until the spot is within --goal x ball radius of the ball center
  6. every observed (spot_u, spot_v, pan, tilt) pair is used to fit the
     pixel->tick pointer written to configs/pointer-<pose>.json for demo_run

Every move approaches from the same side (overshoot then return) because the
laser tilt joint binds. If a commanded move does not move the spot, the next
try approaches from farther away. Each pulse goes through LaserInterlock
(armed, 5 s ON budget, 3 s cooldown, throttle check). On any exit: laser OFF,
towers home, PWM OFF. Unobserved pulses are logged as such, never filled in.
"""

import argparse
import csv
import json
import statistics
import sys
import threading
import time
from datetime import datetime
from math import hypot
from pathlib import Path

from hw.laser import LaserInterlock, open_laser, read_throttled
from hw.limits import DEFAULT_LIMITS_PATH, LimitError, load_axis_limits
from hw.pca9685 import PCA9685, ServoRig, open_bus
from src.control.targets import Ball
from src.sensing.calib import CalibrationError, Point, estimate_jacobian, fit_affine_pointer, propose_correction

LASER_AXES = ("laser_pan", "laser_tilt")
HEAD_AXES = ("head_pan", "head_tilt")
HIT_RATIO = 0.5  # approved hit criterion (2026-12-14 22:44); a pointer is saved only below it
APPROACH = {"laser_pan": 8, "laser_tilt": 12}  # ticks below target before the final move
FAR_APPROACH = {"laser_pan": 20, "laser_tilt": 30}


class AimError(RuntimeError):
    pass


class Aimer:
    def __init__(self, rig, interlock, grab, find_spot, *, sleep=time.sleep, clock=time.monotonic,
                 log=print, settle_s=0.35, on_s=0.4, record=None):
        self.rig, self.interlock, self.grab, self.find_spot = rig, interlock, grab, find_spot
        self.sleep, self.clock, self.log = sleep, clock, log
        self.settle_s, self.on_s = settle_s, on_s
        self.record = record or (lambda **row: None)
        self.pairs = []
        self.pulses = 0
        self.last_frames = None

    @property
    def pos(self):
        return self.rig.current["laser_pan"], self.rig.current["laser_tilt"]

    def go(self, pan, tilt, approach=APPROACH):
        self.interlock.update(False, False, False)  # never move with the laser ON
        self.rig.move({"laser_pan": pan, "laser_tilt": tilt}, approach=approach)

    def pulse(self, phase):
        """OFF frame, short ON, ON frame, OFF. Returns Point or None."""
        self.interlock.update(False, False, False)
        self.sleep(self.settle_s)
        off = self.grab()
        deadline = self.clock() + 15.0
        while True:
            on, reason = self.interlock.update(True, True, True)
            if on:
                break
            if reason not in ("cooldown", "max_on", "throttled") or self.clock() > deadline:
                raise AimError(f"laser not allowed ON: {reason}")
            self.sleep(0.5)  # wait out the ON budget cooldown or a Pi under-voltage spell
        self.sleep(self.on_s)
        frame_on = self.grab()
        self.interlock.update(False, False, False)
        self.pulses += 1
        self.last_frames = (off, frame_on)
        spot = self.find_spot(off, frame_on)
        pan, tilt = self.pos
        if spot is not None:
            self.pairs.append((spot[0], spot[1], pan, tilt))
        self.record(phase=phase, pan=pan, tilt=tilt, spot=spot)
        return Point(*spot) if spot is not None else None

    def find(self, window, step=12, max_pulses=60):
        """Search outward from home inside the window until the spot is visible.

        Pan offsets cost twice as much as tilt offsets, so the search covers the
        tilt range (where a spot on the floor is fixed) before wide pan sweeps.
        """
        home_pan, home_tilt = self.pos
        (pan_lo, pan_hi), (tilt_lo, tilt_hi) = window
        candidates = []
        for dp in range(pan_lo - home_pan, pan_hi - home_pan + 1, step):
            for dt in range(tilt_lo - home_tilt, tilt_hi - home_tilt + 1, step):
                candidates.append((hypot(2 * dp, dt), home_pan + dp, home_tilt + dt))
        candidates.sort()
        for _, pan, tilt in [(0, home_pan, home_tilt)] + candidates[:max_pulses]:
            self.go(pan, tilt)
            spot = self.pulse("find")
            if spot is not None:
                self.log(f"spot found at pan={pan} tilt={tilt}: ({spot.u:.1f}, {spot.v:.1f})")
                return spot
        raise AimError("laser spot never appeared in the camera image inside the search window")

    def jacobian(self, base_spot, d=10):
        """Image motion per tick from pulses at +-d on each axis.

        A spot found near the frame edge may leave the frame on one side, so
        each axis uses the central difference when both sides are seen and a
        one-sided difference against the base spot otherwise.
        """
        base_pan, base_tilt = self.pos
        for step in (d, max(4, d // 2)):
            seen = {}
            for name, dp, dt in (("p-", -step, 0), ("p+", step, 0), ("t-", 0, -step), ("t+", 0, step)):
                self.go(base_pan + dp, base_tilt + dt)
                seen[name] = self.pulse("jacobian")
            self.go(base_pan, base_tilt)
            base = self.pulse("jacobian") or base_spot
            cols = []
            for minus, plus in (("p-", "p+"), ("t-", "t+")):
                a, b = seen[minus], seen[plus]
                if a is not None and b is not None:
                    cols.append(((b.u - a.u) / (2 * step), (b.v - a.v) / (2 * step)))
                elif b is not None and base is not None:
                    cols.append(((b.u - base.u) / step, (b.v - base.v) / step))
                elif a is not None and base is not None:
                    cols.append(((base.u - a.u) / step, (base.v - a.v) / step))
                else:
                    cols.append(None)
            if None not in cols:
                (dupan, dvpan), (dutilt, dvtilt) = cols
                try:
                    # points 2*step apart so the minimum-shift check sees the real pixel motion
                    return estimate_jacobian(Point(0, 0), Point(2 * step * dupan, 2 * step * dvpan), Point(0, 0),
                                             Point(2 * step * dutilt, 2 * step * dvtilt), step_ticks=step), base
                except CalibrationError as exc:
                    self.log(f"jacobian with step {step} failed: {exc}")
            else:
                self.log(f"jacobian with step {step}: spot missing on both sides of an axis")
        raise AimError("could not measure the laser response")

    def converge(self, ball, jac, spot, goal_ratio=0.3, max_iter=10):
        target = Point(ball.u, ball.v)
        approach = APPROACH
        misses = at_limit = 0
        last_seen = self.pos
        for _ in range(max_iter + 3):
            if spot is not None:
                misses = 0  # count consecutive misses only
                last_seen = self.pos
                err = hypot(spot.u - ball.u, spot.v - ball.v)
                self.log(f"aim pan={self.pos[0]} tilt={self.pos[1]} err={err:.1f}px ({err / ball.r:.2f} r)")
                if err <= goal_ratio * ball.r:
                    return spot, err
                dpan, dtilt = propose_correction(target, spot, jac, gain=0.8, max_step_ticks=20)
                if round(dpan) == 0 and round(dtilt) == 0:
                    return spot, err  # below one tick: cannot improve further
                before = spot
                clamps = self.rig.clamp_events
                self.go(round(self.pos[0] + dpan), round(self.pos[1] + dtilt), approach)
                if self.rig.clamp_events > clamps:
                    at_limit += 1
                    if at_limit >= 2:
                        raise AimError(f"ball is beyond the laser's reach (stuck at the limit, ticks {self.pos})")
                else:
                    at_limit = 0
                spot = self.pulse("converge")
                expected = hypot(jac.du_dpan * dpan + jac.du_dtilt * dtilt, jac.dv_dpan * dpan + jac.dv_dtilt * dtilt)
                if spot is not None and expected >= 3 and hypot(spot.u - before.u, spot.v - before.v) < 0.3 * expected:
                    self.log("spot did not move as commanded: retrying from farther away")
                    approach = FAR_APPROACH
                    self.go(*self.pos, approach)
                    spot = self.pulse("unstick")
                else:
                    approach = APPROACH
            else:
                misses += 1
                if misses > 3:
                    break
                if misses == 1:
                    self.go(*self.pos, FAR_APPROACH)  # binding joint? retry the same aim from farther away
                    spot = self.pulse("retry")
                else:
                    # Hidden (e.g. behind the ball, seen from the other tower): back off halfway
                    # toward the last aim where the spot was visible (2026-12-15 02:13).
                    pan = round((self.pos[0] + last_seen[0]) / 2)
                    tilt = round((self.pos[1] + last_seen[1]) / 2)
                    self.log(f"spot hidden: backing off halfway to {pan, tilt}")
                    self.go(pan, tilt, FAR_APPROACH)
                    spot = self.pulse("backoff")
        if spot is None:
            raise AimError("spot lost near the ball (possibly on the ball surface); not counted as a hit")
        return spot, hypot(spot.u - ball.u, spot.v - ball.v)

    def extra_pairs(self, span=8, tilt_factor=2):
        """Four pulses around the aim; tilt goes farther (measured tilt response is weak)."""
        base = self.pos
        ts = tilt_factor * span
        for dp, dt in ((-span, -ts), (span, -ts), (-span, ts), (span, ts)):
            self.go(base[0] + dp, base[1] + dt)
            self.pulse("extra")
        self.go(*base)


def search_window(limits, pan_span, tilt_up, tilt_down=10, pan_center=None):
    pan, tilt = limits["laser_pan"], limits["laser_tilt"]
    c = pan.home_tick if pan_center is None else pan_center
    return ((max(pan.min_tick, c - pan_span), min(pan.max_tick, c + pan_span)),
            (max(tilt.min_tick, tilt.home_tick - tilt_up), min(tilt.max_tick, tilt.home_tick + tilt_down)))


def median_ball(detect, grab, frames=3, max_frames=10, save=None):
    balls, tried, frame = [], 0, None
    while len(balls) < frames and tried < max_frames:
        frame = grab()
        tried += 1
        boxes = detect(frame)
        if boxes:
            balls.append(Ball.from_box(boxes[0]))
    if len(balls) < 2:
        if save is not None and frame is not None:
            save(frame)
        raise AimError(f"YOLO saw the ball in {len(balls)}/{tried} frames; check the scene")
    return Ball(statistics.median(b.u for b in balls), statistics.median(b.v for b in balls),
                statistics.median(b.r for b in balls), statistics.median(b.score for b in balls))


def run(aimer, ball, limits, pose, pan_span, tilt_up, goal_ratio):
    spot = aimer.find(search_window(limits, pan_span, tilt_up, pan_center=aimer.pos[0]))
    jac, spot = aimer.jacobian(spot)
    spot, err = aimer.converge(ball, jac, spot, goal_ratio=goal_ratio)
    if err > HIT_RATIO * ball.r:
        raise AimError(f"did not converge: error {err / ball.r:.2f} x radius > {HIT_RATIO}; no pointer saved")
    aim = aimer.pos
    for span in (None, 8, 20, 35, 50):  # widen extra pairs until the fit is well spread
        if span is not None:
            aimer.extra_pairs(span)
        try:
            pointer = fit_affine_pointer(aimer.pairs, pose)
            break
        except CalibrationError as exc:
            aimer.log(f"pointer fit with {len(aimer.pairs)} pairs failed: {exc}")
    else:
        raise AimError("aimed, but the spot pairs never spread enough to fit a pointer")
    aimer.go(*aim)
    return spot, err, jac, pointer


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pose", default="center")
    p.add_argument("--start-pan", type=int, default=None,
                   help="laser pan ticks to start the spot search from (default: laser home); "
                        "for a turned camera pose use about home + (head_pan - head home)")
    p.add_argument("--head-pan", type=int, default=None,
                   help="camera pan ticks for this pose (default: home); saved in the pointer for demo_run search")
    p.add_argument("--limits", type=Path, default=DEFAULT_LIMITS_PATH)
    p.add_argument("--profile", type=Path, default=Path("configs/pi3-first.json"))
    p.add_argument("--pan-span", type=int, default=60)
    p.add_argument("--tilt-up", type=int, default=90, help="search at most this many ticks above tilt home")
    p.add_argument("--goal", type=float, default=0.3, help="stop when error <= goal x ball radius")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    try:
        limits = load_axis_limits(args.limits, axes=LASER_AXES)
        head = load_axis_limits(args.limits, axes=HEAD_AXES)
    except LimitError as exc:
        sys.exit(f"Refusing to start: {exc}")

    from src.control.demo_run import LatestFrame, start_capture, yolo_detector
    from tools.calib_capture import full_frame_spot

    detect, detector_meta = yolo_detector(args)
    print("Laser will pulse briefly (<= 0.4 s each) toward the floor/wall in front of the camera.")
    if not args.dry_run and input("Beam path clear of people, you are beside the rig? Type ARM: ").strip() != "ARM":
        sys.exit("Not armed; nothing moved.")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path("logs/raw") / f"aim-{args.pose}-{stamp}{'-dry' if args.dry_run else ''}"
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

    stream = (out / "aim.csv").open("w", newline="")
    writer = csv.writer(stream)
    writer.writerow(("t", "phase", "pan_tick", "tilt_tick", "spot_u_px", "spot_v_px", "throttled"))
    t0 = time.monotonic()

    def record(phase, pan, tilt, spot):
        writer.writerow((f"{time.monotonic() - t0:.3f}", phase, pan, tilt,
                         f"{spot[0]:.1f}" if spot else "", f"{spot[1]:.1f}" if spot else "",
                         "" if interlock.throttled is None else hex(interlock.throttled)))
        stream.flush()

    aimer = Aimer(rig, interlock, grab, full_frame_spot, record=record)
    result = {"pose": args.pose, "started": stamp, "dry_run": args.dry_run, **detector_meta}
    code = 0
    try:
        pca.start()
        rig.home()
        held = {"head_pan": head["head_pan"].home_tick, "head_tilt": head["head_tilt"].home_tick}
        if args.head_pan is not None:
            held["head_pan"] = rig.move({"head_pan": args.head_pan})["head_pan"]  # clamped to measured limits
        result["head"] = held
        if args.start_pan is not None:
            rig.move({"laser_pan": args.start_pan}, approach=APPROACH)  # clamped to measured limits
        result["start_pan"] = rig.current["laser_pan"]
        time.sleep(1.5)  # camera settles at its pose
        def save_frame(frame):
            import cv2

            cv2.imwrite(str(out / "no-ball.jpg"), frame)

        ball = median_ball(detect, grab, save=save_frame)
        result["ball"] = vars(ball)
        print(f"Ball at ({ball.u:.1f}, {ball.v:.1f}) r={ball.r:.1f}px")
        interlock.arm()
        spot, err, jac, pointer = run(aimer, ball, limits, args.pose, args.pan_span, args.tilt_up, args.goal)
        result.update(final_spot=[spot.u, spot.v], err_px=err, err_ratio=err / ball.r, aim_ticks=list(aimer.pos),
                      jacobian=vars(jac), pointer=pointer.to_json(), pairs=len(aimer.pairs), pulses=aimer.pulses)
        target = Path("configs") / f"pointer-{args.pose}.json"
        learned = Path("configs") / f"learned-{args.pose}.json"
        if learned.exists():  # hits learned against the old calibration must not mix with the new one
            learned.rename(learned.with_name(f"learned-{args.pose}-before-{stamp}.json"))
            print(f"Archived {learned} (recalibrated)")
        target.write_text(json.dumps({**pointer.to_json(), "approach": APPROACH, "head": held, "ball_r": ball.r, "source": str(out),
                                      "fitted_at": stamp}, indent=2) + "\n")
        print(f"AIMED: error {err:.1f}px = {err / ball.r:.2f} x radius at ticks {aimer.pos}; "
              f"pointer -> {target} (RMS {pointer.rms_ticks:.2f} ticks, {len(aimer.pairs)} pairs, {aimer.pulses} pulses)")
    except (AimError, CalibrationError) as exc:
        result["error"] = str(exc)
        print(f"AIM FAILED: {exc}")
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
