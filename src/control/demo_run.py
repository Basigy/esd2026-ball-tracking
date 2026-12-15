"""Fixed camera + laser tower demo runner (L1-L4). Run on the Pi beside the rig.

    # dry run (fake PCA9685 bus, fake laser; camera/YOLO real if available)
    python -m src.control.demo_run --dry-run --csi --scenario L1 --pointer configs/pointer-center.json
    # real run (student only, beside the rig; type a + Enter to arm, q + Enter to quit)
    python -m src.control.demo_run --csi --scenario L1 --pointer configs/pointer-center.json

YOLO (native NCNN, configs/pi3-first.json) detects the balls. The laser moves
OFF, turns ON only after arrival through hw.laser.LaserInterlock, and turns
OFF at once when the target is lost. Hit measurement compares the OFF
reference frame taken after arrival with later ON frames (src.sensing.spot).
On exit: laser OFF, both towers ramp home, all PWM outputs OFF.
"""

import argparse
import csv
import json
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from hw.laser import FakeLaser, LaserInterlock, Watchdog, open_laser, read_throttled
from hw.limits import DEFAULT_LIMITS_PATH, LimitError, load_axis_limits
from hw.pca9685 import PCA9685, ServoRig, open_bus
from src.control.demo_machine import CONFIRM, MOVE, POINT, SETTLE, WAIT, DemoMachine, MachineConfig
from src.control.targets import Ball, TargetTracker
from src.sensing.calib import AffinePointer, FloorPointer, fit_depth_pointer, fit_local_pointer, load_pointer

SCENARIOS = {"L1": ("A",), "L2": ("A",), "L3": ("A", "B"), "L4": ("A",), "TRAIN": ("A",)}
LASER_AXES = ("laser_pan", "laser_tilt")
HEAD_AXES = ("head_pan", "head_tilt")
SPOT_DELAY_S = 0.15  # ON frames received sooner than this after switch-on are not measured
FIELDS = (
    "t", "tick", "frame_ts", "u_px", "v_px", "r_px", "detected", "n_balls", "role", "phase", "event",
    "aim_pan_tick", "aim_tilt_tick", "pan_tick", "tilt_tick", "head_pan_tick", "head_tilt_tick",
    "laser_on", "laser_reason", "armed", "throttled", "proc_ms",
    "spot_measured", "spot_found", "spot_u_px", "spot_v_px", "err_px", "err_ratio", "shot", "pose",
)


# -- frame sources -------------------------------------------------------------

class LatestFrame:
    """Keep only the newest frame (old frames would add latency)."""

    def __init__(self):
        self.cond = threading.Condition()
        self.frame = None
        self.closed = False
        self.error = None
        self.received = self.dropped = 0
        self.full = self.got_full = None   # camera-size frame matching self.frame (--hires-spot)

    def put(self, image, ts, full=None):
        with self.cond:
            if self.frame is not None:
                self.dropped += 1
            self.frame, self.full = (image, ts), full
            self.received += 1
            self.cond.notify()

    def close(self, error=None):
        with self.cond:
            self.closed, self.error = True, error
            self.cond.notify_all()

    def get(self, timeout):
        with self.cond:
            self.cond.wait_for(lambda: self.frame is not None or self.closed, timeout)
            frame, self.frame = self.frame, None
            self.got_full, self.full = self.full, None
            if frame is None and self.closed:
                raise EOFError(self.error or "input ended")
            return frame


FULL_FRAME = [None]
# Scenario 7 only (student 2026-12-15 14:1x, opt-in --hires-spot): look for the laser dot around the
# ball in the camera-size frame (4x the detection px) first; a far dot is under 1 px at 320x180.
HIRES_SPOT = [False]


def start_capture(args, buffer, stop, clock=time.monotonic):
    def worker():
        try:
            from src.sensing.observe import open_source, resize_for_detection

            source_args = argparse.Namespace(demo=False, csi=args.csi, usb=None, video=args.video)
            with open_source(source_args) as (_, frames):
                period = 1 / args.video_fps if args.video else 0
                next_at = clock()
                for image in frames:
                    if stop.is_set():
                        break
                    if period:
                        time.sleep(max(0.0, next_at - clock()))
                        next_at += period
                    FULL_FRAME[0] = image   # camera size (640x360) for the laptop view
                    buffer.put(resize_for_detection(image), clock(), image if HIRES_SPOT[0] else None)
        except Exception as exc:  # reported by the main loop
            buffer.close(exc)
        else:
            buffer.close()

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return thread


def yolo_detector(args):
    from src.sensing.native_ncnn import NcnnBallDetector
    from src.sensing.run_profile import load_profile, model_hashes

    profile = load_profile(args.profile)
    weights = Path(profile["weights"])
    hashes = model_hashes(weights, profile["model_files_sha256"])
    detector = NcnnBallDetector(weights, profile["imgsz"], profile["confidence"], profile["threads"])
    from src.sensing.ball_color import ColorCheckedDetector, WEAK_CONF, HUE
    checked = ColorCheckedDetector(detector, profile["confidence"])
    return checked, {"profile": str(args.profile), "model_sha256": hashes, "ncnn": detector.version,
                                "color_check": {"weak_conf": WEAK_CONF, "hue": list(HUE)}}


# -- runner ----------------------------------------------------------------------

SPOT_BORDER_PX = 8  # agent assumption: full-frame fallback ignores this border
# Spot not in view for HUNT_AFTER measured frames: probe tilt around the aim (laser OFF while moving).
# Rig 2026-12-15 02:56: right pose, aim tilt 384 put the spot out of view (student: "up/down is the problem").
HUNT_AFTER = 2
# Stuck tilt (rig 2026-12-15 03:16: tilt 386 -> 467 commanded, spot stayed at v=81):
# commanded tilt moved >= STUCK_TICKS but the spot moved < STUCK_PX -> do not learn, re-approach.
STUCK_TICKS, STUCK_PX = 12, 3.0
STUCK_FAR_TICKS, STUCK_BELOW_TICKS = 40, 30   # agent assumption
# Spot servo with the laser ON (student 2026-12-15 03:3x): small corrections every frame instead of
# OFF -> move -> settle -> OFF frame -> ON (1.75 s median per correction in the 03:16 TRAIN run).
SERVO_MAX_TICKS = 6      # per axis per frame while ON (student-approved bound)
SERVO_BIG_TICKS = 15     # larger corrections go through the laser-OFF refine
SERVO_GAIN = 0.8
# stop correcting inside 0.2 r. Sim with the on-ball dot visible: median error 0.13 r at 0.25, 0.04 r at 0.15;
# rig 12:2x at 0.15: measured 0.16-0.18 r and the servo crept 1 tick per frame without the spot moving.
SERVO_TOL_RATIO = 0.2
# TRAIN: the servo visits these goals (ball radii offsets) before the center, one sample per frame
TRAIN_GOALS = ((1.2, 0), (0, 1.2), (-1.2, 0), (0, -1.2))  # then the center
TRAIN_GOAL_FRAMES = 6    # move on from a goal after this many measured frames
SPOT_LEARN_RATIO = 2.5   # agent assumption: spots this close to the ball are at its depth
# TRAIN: probe aims around each ball placement, as pixel offsets in ball radii (du, dv),
# turned into ticks through the current pointer so the spread suits any distance.
PROBES = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1))
HUNT_TILT = (-15, 15, -30, 30, -45, 45)   # agent assumption; + = down
# Spot unseen right after a shot may sit ON the yellow ball (invisible) -- a hit. Before hunting, peek:
# with the laser ON, step the aim PEEK_RADII radii sideways (<= SERVO_MAX_TICKS per frame). A spot
# appearing beside the ball proves the shot was close; the servo then brings it back and holds.
PEEK_RADII = 1.5
# Directions to peek in (radii; first entry's u is flipped toward the frame center). An object right
# next to the ball (student 2026-12-15 10:2x) can hide one side, so the other side and the floor in
# front of the ball are tried next.
PEEK_DIRS = ((PEEK_RADII, 0.0), (-PEEK_RADII, 0.0), (0.0, PEEK_RADII))


# Where on the floor map to aim for a ball at (u, v) radius r: v + FLOOR_AIM_CONTACT * r. 1.0 aims at
# the ball's floor contact, i.e. its bottom edge: the beam grazes it and lands in front (rig 2026-12-15
# 11:3x, spots at 1.2-1.6 r below the center). The laser sits next to the camera, so the floor point
# seen right behind the ball center (0.0) puts the beam through the center.
FLOOR_AIM_CONTACT = 0.0
# A 'spot' this many radii from the ball is noise, not a miss: real first-shot misses on the site table
# were 1.2-1.6 r; the 2026-12-15 12:0x camera dry run (no laser) found one at 6.9 r and refined 93 ticks.
SPOT_MAX_RATIO = 2.5   # floor-map poses only (derived poses miss by more at first)
SPOT_MIN_PX = 25.0     # ... but a small far ball may miss by a few radii: 2.19 r = 16 px was real (14:1x)
# Rig 2026-12-15 14:3x demo 1: a static reflection 3.4 r (45 px) from the ball was chased for 13 s.
# All site spots >2.5 r and >25 px since 05:00 were false (12 of 12: stale reference, edge ball,
# reflections); the far-ball first shots (1.9-2.2 r, <= 16 px) stay accepted.
# ... and never farther than this many px: rig 2026-12-15 13:5x L3 B (r 25) took a reflection 83 px
# away (3.3 r) as the spot and refined tilt +43 ticks; the real misses today were <= 41 px.
SPOT_MAX_PX = 60.0
# Camera follow (student 2026-12-15 13:3x: "turn the camera a little" while the ball rolls). The camera
# pans at most HEAD_FOLLOW_MAX ticks from its pose; ball and spot pixels are shifted back to the pose's
# image (PX_PER_HEAD_TICK) so the pose's laser map stays valid. Values: assumptions.
HEAD_FOLLOW_MAX = 30
HEAD_FOLLOW_STEP = 8          # ticks per frame
HEAD_FOLLOW_EDGE = (90, 230)  # follow when the ball's image u leaves this band (320 px wide image)
HOLD_FOR_HIT_S = [8.0]   # keep pointing past the dwell until one measured hit, at most this long more
PEEK_ENABLED = [False]   # side peeks when the dot is not seen: off since 14:4x (laser went back and forth)
HUNT_ENABLED = [False]   # tilt hunts after the peeks: off since 14:4x (they swept a good aim away)
KEEP_TARGET = [True]   # tests switch it off for the positive control
PX_PER_HEAD_TICK = 2.0   # image shift per camera pan tick (left floor map vs center: 140 px for 70 ticks)
STATIC_PX = 3.0          # a spot that moved less than this ...
STATIC_PAN_TICKS = 8.0   # ... while the pan moved this much is not the laser
FLICKER = []   # (u, v) of scene flicker found with the laser OFF at start (see find_flicker)


def find_flicker(grab, pairs=8, sleep=time.sleep):
    """Laser-OFF frame pairs: any 'spot' found is flicker (LED, screen), never the laser."""
    from tools.grid_sweep import flicker_mask
    from tools.calib_capture import full_frame_spot

    return flicker_mask(grab, full_frame_spot, pairs, sleep)


POSE_NOW = [""]   # name of the camera pose the frames come from (set by the Runner)
POSE_FLICKER = [None]   # path of configs/flicker-spots.json, set by main() (tests keep it unset)


def pose_flicker():
    """Per-pose bright points that are never the laser, kept across runs (static_spot adds to it).

    Rig 2026-12-15: a reflection at (85-86, 46) in the left pose was taken as the laser at 11:2x and
    again at 12:5x, pulling the aim 11 ticks right and 18 down."""
    if POSE_FLICKER[0] is None:
        return []
    try:
        data = json.loads(POSE_FLICKER[0].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [tuple(p) for p in data.get(POSE_NOW[0], [])]


def remember_pose_flicker(point):
    if POSE_FLICKER[0] is None:
        return
    try:
        data = json.loads(POSE_FLICKER[0].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data.setdefault(POSE_NOW[0], []).append([round(point[0], 1), round(point[1], 1)])
    try:
        POSE_FLICKER[0].write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    except OSError:
        pass


def measure_spot(off_ref, image, ball):
    found = _measure_spot(off_ref, image, ball)
    if found is not None and any((found[0] - u) ** 2 + (found[1] - v) ** 2 <= 15 ** 2
                                 for u, v in FLICKER + pose_flicker()):
        return None
    return found


def spot_too_far(spot, ball):
    d = ((spot[0] - ball.u) ** 2 + (spot[1] - ball.v) ** 2) ** 0.5
    return d > min(max(SPOT_MAX_RATIO * ball.r, SPOT_MIN_PX), SPOT_MAX_PX)


def measure_spot_hires(off_full, full, ball):
    """ball in detection px -> spot in detection px, searched at camera size around the ball."""
    from src.sensing.spot import detect_red_spot, detect_spot_on_ball

    if off_full is None or full is None or off_full.shape != full.shape:
        return None
    k = full.shape[1] / 320.0
    u, v, r = ball.u * k, ball.v * k, ball.r * k
    h, w = full.shape[:2]
    half = max(8.0 * k, 2.5 * r)
    roi = (max(0, int(u - half)), max(0, int(v - half)), min(w, int(u + half) + 1), min(h, int(v + half) + 1))
    found = detect_red_spot(off_full, full, roi, max_area_px=int(120 * k * k))
    if found is None:
        found = detect_spot_on_ball(off_full, full, u, v, r, min_area_px=3)
    if found is None:
        return None
    p = (found.point.u / k, found.point.v / k)
    if any((p[0] - fu) ** 2 + (p[1] - fv) ** 2 <= 15 ** 2 for fu, fv in FLICKER + pose_flicker()):
        return None
    return p


def person_in_path(box, ball):
    """A person box near the ball or behind it (where a miss or an overshoot would go).

    Rig 2026-12-15 13:1x: a person seated far behind the table kept the laser OFF for a whole run;
    that one was in the beam's extension (u 72-101 vs ball 110-135), so it still blocks. A person
    off to the side, away from the ball and its line of fire, no longer does.
    """
    if ball is None:
        return True
    x1, y1, x2, y2 = box[:4]
    margin = 3.0 * ball.r
    return x2 >= ball.u - margin and x1 <= ball.u + margin and y1 <= ball.v + 2.0 * ball.r


# --palm (student 2026-12-15 15:5x: a ball held up on a hand). The table map assumes the ball sits on the
# table; a held ball shows far above the table spot its size gives. Fit on 2261 center-pose table frames
# today: v = f(u, r), RMSE 3.4 px; of 3243 table frames 2 lift > 15 px, 1 > 20 px; a held ball (08:37)
# lifted 56-75 px. Off by default; nothing changes without the flag.
PALM = [False]
PALM_COEF = (124.575032, -0.007993, 0.000168, -332.773907, -0.381541)   # 1, u, u^2, 1/r, u/r
PALM_MIN_PX = 20.0
PALM_TICKS_PER_PX = 0.5    # 0.41 (pan-map assumption) left the dot 4-16 px below held balls (rig 16:0x, 5 dots)
PALM_SCENE_FRACTION = 0.10   # a held hand trembles (5-8 % in the 08:37 pairs)


def table_v(u, r):
    c = PALM_COEF
    return c[0] + c[1] * u + c[2] * u * u + c[3] / r + c[4] * u / r


def palm_lift(ball, pose="center"):
    """Pixels the ball sits above where a table ball of its size would show (center pose only)."""
    if not PALM[0] or ball is None or pose != "center" or ball.r <= 3:
        return 0.0
    lift = table_v(ball.u, ball.r) - ball.v
    return lift if lift > PALM_MIN_PX else 0.0


def palm_ticks(pointer, ball):
    """Aim at the table spot under the ball, then raise the laser by the lift (tilt + = down)."""
    lift = palm_lift(ball, getattr(pointer, "pose", "center"))
    if lift <= 0.0:
        return pointer.to_ticks(ball.u, ball.v, ball.r)
    pan, tilt = pointer.to_ticks(ball.u, ball.v + lift, ball.r)
    return pan, tilt - PALM_TICKS_PER_PX * lift


def palm_same_kind(a, b, pose="center"):
    """Both held or both on the table: only then may a correction carry from one aim to the next."""
    return (palm_lift(a, pose) > 0) == (palm_lift(b, pose) > 0)


SCENE_CHANGE_FRACTION = 0.01   # site pairs 2026-12-15: hand/person 11.6 %, laser only 0.0 % (5 pairs)
SCENE_WINDOW_RATIO = 2.0       # rig 13:4x: 5 r reached people behind the table


def scene_changed(off_ref, image, balls=(), level=40):
    limit = PALM_SCENE_FRACTION if any(palm_lift(b) > 0 for b in balls) else SCENE_CHANGE_FRACTION
    return scene_fraction(off_ref, image, balls, level) > limit


def scene_fraction(off_ref, image, balls=(), level=40):
    """True when much of the frame changed apart from the balls (a rolling ball is not a scene change)."""
    import numpy as np

    d = image.astype(np.int16) - off_ref.astype(np.int16)
    d = d - np.median(d, axis=1, keepdims=True).astype(np.int16)   # light flicker bands
    big = np.abs(d).max(axis=2) > level
    if balls:
        h, w = big.shape
        yy, xx = np.ogrid[:h, :w]
        for b in balls:
            big &= (xx - b.u) ** 2 + (yy - b.v) ** 2 > (1.5 * b.r) ** 2
        # Only the area around the ball matters for the spot (rig 13:1x: a person moving far behind
        # the table blocked every spot check). Window: SCENE_WINDOW_RATIO radii around the first ball.
        # Rig 13:4x L3: people talking behind the table (v 33-56) and someone passing on the left
        # flagged every ON frame with a 5 r window (camera-only check, no laser: 1228-3752 px changed).
        b = balls[0]
        half = max(25.0, SCENE_WINDOW_RATIO * b.r)
        x0, x1 = max(0, int(b.u - half)), min(w, int(b.u + half) + 1)
        y0, y1 = max(0, int(b.v - half)), min(h, int(b.v + half) + 1)
        big = big[y0:y1, x0:x1]
    return float(big.mean())


def _measure_spot(off_ref, image, ball):
    from src.sensing.spot import detect_red_spot, detect_spot_on_ball

    h, w = image.shape[:2]
    half = max(8.0, 2.5 * ball.r)
    roi = (max(0, int(ball.u - half)), max(0, int(ball.v - half)),
           min(w, int(ball.u + half) + 1), min(h, int(ball.v + half) + 1))
    found = detect_red_spot(off_ref, image, roi)
    if found is None:
        found = detect_spot_on_ball(off_ref, image, ball.u, ball.v, ball.r)   # faint dot on the felt
    if found is None:
        # A one-shot aim far off the ball (e.g. ball at the frame edge, 2026-12-15 01:40)
        # lands outside the ball ROI; search the whole frame so the refine can still act.
        # Keep away from the frame border: at 02:52 a 2-px-from-edge false spot (u=318 of 320)
        # was taken as the laser and the refine jumped 32 ticks the wrong way.
        m = SPOT_BORDER_PX
        found = detect_red_spot(off_ref, image, (m, m, w - m, h - m))
    if found is None:
        return None
    return found.point.u, found.point.v


class Pose:
    """A fixed camera pose with its own pixel->laser pointer (auto_aim --pose NAME --head-pan N)."""

    def __init__(self, name, head, pointer, approach=None, learner=None):
        self.name, self.head, self.pointer, self.approach = name, head, pointer, approach
        self.learner = learner


class Learner:
    """Online learning of the depth-aware pointer for one camera pose.

    Each confirmed hit adds (u, v, r, pan, tilt) where (pan, tilt) is the aim
    corrected by the measured spot; the pointer is refitted right away and the
    samples are saved so later runs start from what earlier runs learned.
    """

    OWN_ENOUGH = 6  # seeds (borrowed from another pose) are dropped once the pose has this many own samples

    def __init__(self, base, r0, path=None, seed=()):
        self.base, self.r0, self.path = base, r0, path
        self.seeds, self.own = [tuple(x) for x in seed], []
        if path is not None and Path(path).exists():
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            samples = [tuple(x) for x in data.get("samples", [])]
            n = int(data.get("seed_n", 0))
            self.seeds, self.own = samples[:n], samples[n:]
        self.pointer = self._fit()
        self.added = 0

    def _fit(self):
        # Floor-map poses: the map already knows where on the table a ball is; learn only a local
        # correction. Other poses keep the global depth fit underneath the local correction.
        samples = self._fit_samples()
        if isinstance(self.base, FloorPointer):
            return fit_local_pointer(self.base, samples)
        return fit_local_pointer(fit_depth_pointer(self.base, self.r0, samples), samples)

    def _fit_samples(self):
        if len(self.own) >= self.OWN_ENOUGH:
            self.seeds = []  # Rig 03:16: seeded center samples raised the right pose's LOO error 8.0 -> 11.1 ticks
        return self.seeds + self.own

    def add(self, sample):
        self.own.append(tuple(sample))
        self.pointer = self._fit()
        self.added += 1
        if self.path is not None:
            Path(self.path).write_text(json.dumps({**self.pointer.to_json(), "seed_n": len(self.seeds),
                                                   "samples": [list(x) for x in self.seeds + self.own]},
                                                  indent=1) + "\n", encoding="utf-8")
        return self.pointer


def derive_pose_pointer(first, name, head_pan):
    """Pointer for an uncalibrated camera pose, derived from the first (calibrated) pose.

    Turning the camera by d ticks turns its view by about the same angle as the
    laser pan turns for d ticks (same servo type, + = left on both towers), so
    the same pixel needs about d more laser pan ticks. Parallax and horn offsets
    are left to the spot-based refine and the per-pose learner.
    """
    base = getattr(first, "affine", None)
    if base is None:
        base = first.pointer
        while hasattr(base, "base"):   # LocalPointer -> DepthPointer -> AffinePointer
            base = base.base
    d = head_pan - first.head["head_pan"]
    data = {**base.to_json(), "pose": name, "pan": [base.pan[0], base.pan[1], base.pan[2] + d],
            "derived_from": base.pose, "head": {**first.head, "head_pan": head_pan}}
    data["ball_r"] = getattr(first.pointer, "r0", 20.0)
    data["approach"] = first.approach
    return data


class Search:
    """Camera waypoint search: while no usable ball is seen for look_s, step the
    camera tower to the next pose (laser OFF) and switch to that pose's pointer.
    Frames until settle_s after the move are dropped (camera shake, stale buffer)."""

    def __init__(self, poses, look_s=1.5, settle_s=0.6):
        self.poses, self.look_s, self.settle_s = poses, look_s, settle_s
        self.index, self.since, self.ignore_until, self.moves = 0, None, float("-inf"), 0

    @property
    def pose(self):
        return self.poses[self.index]


class Runner:
    def __init__(self, *, detect, rig, interlock, machine, limits, writer, clock=time.monotonic,
                 spot=measure_spot, log=print, approach=None, search=None, snapshot=None, learner=None,
                 view=None, train=False):
        self.detect, self.rig, self.interlock, self.machine = detect, rig, interlock, machine
        self.approach = approach  # {axis: ticks}: final motion from one side (binding joints)
        self.search = search
        self.learner = learner    # Learner for the fixed pose (search poses carry their own)
        self._learned_aim = None
        self.snapshot = snapshot  # callable(name, off, on): saves frames of the first unobserved spot
        self._snapped = False
        self._miss = 0
        self._hunt = None   # (role, base aim, next index)
        self._spot_seen = False  # any spot observed since this target was confirmed
        self.view = view    # LiveView (laptop screen), optional
        self.off_ball = None   # ball when off_ref was taken
        self._head_base, self._head_off = None, 0   # camera follow: pose head pan and the offset from it
        self._head_moved_at = float("-inf")
        self._hit_seen = False
        self._scene_snapped = False
        self.full, self.off_full = None, None   # --hires-spot: camera-size frame and OFF reference
        # Person lockout: agent addition, off by default (student 2026-12-15 13:1x: "remove the safety
        # stop, the person is far away"). --person-guard turns it back on.
        self.person_guard = False
        POSE_NOW[0] = search.pose.name if search is not None else \
            (getattr(getattr(machine, "pointer", None), "pose", "") or "")
        self.train = train  # TRAIN scenario: probe around each ball, learn every observed spot
        self._probe, self._probe_miss = None, 0
        self._last_obs = None   # (role, pan, tilt, spot_u, spot_v) reference for the stuck check
        self._stuck = 0         # consecutive stuck detections for this target
        self._servo_prev = None  # (pan, tilt, spot_u, spot_v) of the previous servo frame
        self._gain = [None, None]  # measured px per tick (pan->u, tilt->v) for this target
        self._moved_at = None    # last servo move while ON: frames before it settled are not measured
        self._servos = 0         # servo corrections for this target (shot = refines + servos)
        self._done = []          # (pose, ball) of targets already pointed at (L3 with camera search)
        self._peek = None        # [role, target aim, arrived] while peeking for a hidden spot
        self._goal = 0           # TRAIN goal index
        self._goal_frames = 0
        self.limits, self.writer, self.clock, self.spot, self.log = limits, writer, clock, spot, log
        self.tracker = TargetTracker()
        self.off_ref = None
        self.tick = 0
        self.start = clock()

    def _approach(self):
        """Approach for the next laser move; after a stuck tilt, come from farther / the other side."""
        approach = dict(self.approach or {})
        if self._stuck == 1:
            approach["laser_tilt"] = STUCK_FAR_TICKS        # from farther above, with more travel
        elif self._stuck >= 2:
            approach["laser_tilt"] = -STUCK_BELOW_TICKS     # from below: final motion upward
        return approach or None

    def clamp_aim(self, aim, margin):
        """Clamp an aim inside the laser limits if it is at most `margin` ticks outside."""
        out = []
        for axis, value in zip(LASER_AXES, aim):
            lim = self.limits[axis]
            if value < lim.min_tick - margin or value > lim.max_tick + margin:
                return None
            out.append(min(max(value, lim.min_tick), lim.max_tick))
        return tuple(out)

    def in_workspace(self, aim):
        return aim is not None and all(
            self.limits[axis].contains(value) for axis, value in zip(LASER_AXES, aim))

    def _hunt_step(self, spot_measured, spot, cmd):
        """Probe tilt offsets while the spot stays out of view; stop as soon as a spot is seen."""
        if spot is not None or cmd.phase != POINT:
            self._miss = 0
            if spot is not None:
                self._hunt, self._spot_seen = None, True
            return ""
        if self._spot_seen:
            # Spot was in view before this correction and vanished after it: it most likely sits
            # on the ball (rig 02:58: hunt moved the laser off a near-hit), so hold, do not hunt.
            return ""
        if not spot_measured:
            return ""
        self._miss += 1
        if self._miss < HUNT_AFTER:
            return ""
        if not PEEK_ENABLED[0]:
            # Student 2026-12-15 14:4x: "if it judges the center, just stop there". The dot is not seen
            # but nothing says it missed (on the yellow felt it is often hidden): hold the aim.
            return ""
        done = bool(self._peek and self._peek.get("role") == cmd.role and self._peek.get("done"))
        peeked = None if done else self._peek_step(cmd)
        if peeked is not None:
            return peeked
        if not HUNT_ENABLED[0]:
            return self._peek_back(cmd)
        if self._hunt is None or self._hunt[0] != cmd.role:
            self._hunt = (cmd.role, self.machine.aim, 0)
        role, base, index = self._hunt
        while index < len(HUNT_TILT):
            target = (base[0], base[1] + HUNT_TILT[index])
            index += 1
            self._hunt = (role, base, index)
            aim = self.machine.nudge(self.clock(), target, f"hunt{index}")
            if aim is not None:
                self.interlock.update(False, False, False)  # OFF before any motion
                self.interlock.new_target()
                self.rig.move(dict(zip(LASER_AXES, aim)), approach=self._approach())
                self.off_ref = None
                self.machine.arrived(self.clock())
                self._miss = 0
                return f"hunt{index}(tilt{HUNT_TILT[index - 1]:+d})"
        return ""

    def _peek_back(self, cmd):
        """All peeks done and no spot seen: the dot sits on the ball (hidden), so walk back to the
        first aim with the laser ON and hold there (rig 2026-12-15 14:4x: a good first aim was left
        for peeks and +-15/30 tilt hunts that swept the laser around the ball)."""
        start = self._peek["start"] if self._peek and self._peek.get("role") == cmd.role else None
        aim = self.machine.aim
        if start is None or aim is None:
            self._spot_seen = True
            return ""
        step = [max(-SERVO_MAX_TICKS, min(SERVO_MAX_TICKS, t - c)) for t, c in zip(start, aim)]
        if abs(step[0]) < 0.5 and abs(step[1]) < 0.5:
            self._spot_seen = True   # back at the first aim: hold, no more searching here
            return "peek_hold"
        moved = self.machine.servo((aim[0] + step[0], aim[1] + step[1]))
        if moved is None:
            self._spot_seen = True
            return ""
        self.rig.move(dict(zip(LASER_AXES, moved)))   # laser stays ON: small step only
        self._moved_at = self.clock()
        return f"peek_back({step[0]:+.0f},{step[1]:+.0f})"

    def _peek_step(self, cmd):
        """Laser ON: walk the aim beside the ball in small steps, trying PEEK_DIRS in turn
        (an object next to the ball can hide one side). Returns an event, or None when all tried."""
        ball, aim = cmd.ball, self.machine.aim
        if ball is None or aim is None or self.machine.config.refine_max <= 0:
            return None
        if self._peek is None or self._peek["role"] != cmd.role:
            self._peek = {"role": cmd.role, "start": aim, "index": -1, "target": None}
        peek = self._peek
        if peek["target"] is None or (abs(peek["target"][0] - aim[0]) < 0.5 and abs(peek["target"][1] - aim[1]) < 0.5):
            # arrived (or not started) and still nothing seen: next direction, measured from the start aim
            peek["index"] += 1
            if peek["index"] >= len(PEEK_DIRS):
                peek["done"] = True
                return None
            side = 1.0 if ball.u < 160 else -1.0   # first toward the frame center
            du, dv = PEEK_DIRS[peek["index"]]
            pointer = self.machine.pointer
            a = pointer.to_ticks(ball.u, ball.v, ball.r)
            b = pointer.to_ticks(ball.u + side * du * ball.r, ball.v + dv * ball.r, ball.r)
            start = peek["start"]
            target = self.clamp_aim((start[0] + b[0] - a[0], start[1] + b[1] - a[1]), 0)
            if target is None:
                return self._peek_step(cmd)
            peek["target"] = target
        target = peek["target"]
        step = [max(-SERVO_MAX_TICKS, min(SERVO_MAX_TICKS, t - c)) for t, c in zip(target, aim)]
        moved = self.machine.servo((aim[0] + step[0], aim[1] + step[1]))
        if moved is None or (abs(moved[0] - aim[0]) < 0.5 and abs(moved[1] - aim[1]) < 0.5):
            peek["target"] = aim  # cannot go there: count as arrived, next direction next time
            return self._peek_step(cmd)
        self.rig.move(dict(zip(LASER_AXES, moved)))   # laser stays ON: small step only
        self._moved_at = self.clock()
        self._miss = HUNT_AFTER - 1   # one more measured frame decides
        return f"peek{peek['index'] + 1}({step[0]:+.0f},{step[1]:+.0f})"

    def _static_check(self, cmd, spot):
        """A 'spot' seen again at the same pixel after the pan moved clearly is not the laser
        (reflection, LED): mask it from now on. Rig 2026-12-15 11:2x: servo chased a fixed (85, 46)."""
        aim = self.machine.aim
        if spot is None or aim is None:
            return ""
        hist = [h for h in getattr(self, "_spot_hist", []) if h[0] == cmd.role]
        for _, pan, tilt, u, v in hist:
            moved = ((aim[0] - pan) ** 2 + (aim[1] - tilt) ** 2) ** 0.5
            # pan alone, or pan+tilt together (rig 12:5x: +3/-6 per step, a fixed (47, 123) chased for
            # 12 ticks); a tilt-only move is left to the stuck-tilt check (binding joint).
            if (spot[0] - u) ** 2 + (spot[1] - v) ** 2 <= STATIC_PX ** 2 and \
                    (abs(aim[0] - pan) >= STATIC_PAN_TICKS or (abs(aim[0] - pan) >= 4 and moved >= STATIC_PAN_TICKS)):
                FLICKER.append((spot[0], spot[1]))
                remember_pose_flicker(spot)
                self._spot_hist = [h for h in hist if (h[3] - spot[0]) ** 2 + (h[4] - spot[1]) ** 2 > STATIC_PX ** 2]
                return f"static_spot({spot[0]:.0f},{spot[1]:.0f})"
        self._spot_hist = (hist + [(cmd.role, aim[0], aim[1], spot[0], spot[1])])[-30:]
        return ""

    def _stuck_check(self, cmd, spot):
        """Flag a tilt that was commanded to move but whose spot did not follow (cumulative)."""
        aim = self.machine.aim
        if spot is None or aim is None or cmd.phase != POINT:
            return ""
        ref = self._last_obs
        if ref is None or ref[0] != cmd.role:
            self._last_obs = (cmd.role, aim[0], aim[1], spot[0], spot[1])
            return ""
        if abs(spot[1] - ref[4]) >= STUCK_PX or abs(aim[0] - ref[1]) >= 4:
            self._last_obs = (cmd.role, aim[0], aim[1], spot[0], spot[1])  # spot followed (or pan moved)
            self._stuck = 0
            return ""
        if abs(aim[1] - ref[2]) >= STUCK_TICKS:
            self._stuck += 1
            self._last_obs = (cmd.role, aim[0], aim[1], spot[0], spot[1])
            return f"stuck_tilt{self._stuck}"
        return ""

    def _keep_target(self, roles, balls, want):
        """While pointing, the target stays the ball nearest to where it was, not the leftmost one
        (rig 2026-12-15 13:3x: the camera turned left during a roll, a second ball came into view at
        the left edge and took role A)."""
        m = self.machine
        ref = m.last_seen or m.aimed_ball
        if not KEEP_TARGET[0] or want is None or m.phase not in (POINT, SETTLE, MOVE) or ref is None or len(balls) < 2 or want not in roles:
            return roles
        near = min(balls, key=lambda b: (b.u - ref.u) ** 2 + (b.v - ref.v) ** 2)
        if near is roles[want]:
            return roles
        roles = dict(roles)
        for k, b in list(roles.items()):
            if b is near:
                roles[k] = roles[want]   # swap
        roles[want] = near
        self.tracker.last.update(roles)
        return roles

    def _du(self):
        return PX_PER_HEAD_TICK * self._head_off

    def _img(self, ball):
        """Pose-image ball -> the camera's current image."""
        return None if ball is None else Ball(ball.u + self._du(), ball.v, ball.r, ball.score)

    def _head_follow(self, cmd):
        """While a roll is followed (or settles), pan the camera a little to keep the ball off the edge."""
        if self._head_base is None or cmd.ball is None or not cmd.event or "track" not in cmd.event:
            return ""
        u = cmd.ball.u + self._du()
        lo, hi = HEAD_FOLLOW_EDGE
        if lo <= u <= hi:
            return ""
        want = (160.0 - u) / PX_PER_HEAD_TICK          # + = turn left (scene moves right)
        step = max(-HEAD_FOLLOW_STEP, min(HEAD_FOLLOW_STEP, want))
        new = max(-HEAD_FOLLOW_MAX, min(HEAD_FOLLOW_MAX, self._head_off + step))
        if abs(new - self._head_off) < 1:
            return ""
        self.rig.move({"head_pan": round(self._head_base + new)})
        actual = self.rig.current.get("head_pan", self._head_base + new)
        self._head_off = actual - self._head_base
        self.off_ref = None   # the OFF reference no longer matches the view
        self._moved_at = self.clock()
        self._head_moved_at = self._moved_at
        return f"cam({self._head_off:+.0f})"

    def _pose_name(self):
        return self.search.pose.name if self.search is not None else ""

    def _head_pan(self, name):
        if self.search is None:
            return None
        for pose in self.search.poses:
            if pose.name == name:
                return pose.head.get("head_pan")
        return None

    def _is_done(self, ball):
        """A ball already pointed at, also when seen from another camera pose: turning the camera
        left by d ticks moves the scene right by about PX_PER_HEAD_TICK * d px (rig 2026-12-15 13:0x
        L3: ball A done at center (123, 96) was taken as B at left (261, 90))."""
        now = self._head_pan(self._pose_name())
        for pose, b in self._done:
            u = b.u
            if pose != self._pose_name():
                then = self._head_pan(pose)
                if now is None or then is None:
                    continue
                u = b.u + PX_PER_HEAD_TICK * (now - then)
            if ((u - ball.u) ** 2 + (b.v - ball.v) ** 2) ** 0.5 <= 2.5 * max(b.r, ball.r):
                return True
        return False

    def _servo_goal(self, ball):
        if not self.train or self._goal >= len(TRAIN_GOALS):
            return ball.u, ball.v, True
        du, dv = TRAIN_GOALS[self._goal]
        return ball.u + du * ball.r, ball.v + dv * ball.r, False

    def _palm(self, ball):
        return palm_lift(ball, getattr(self.machine.pointer, "pose", "center")) > 0

    def _servo_step(self, cmd, spot, on):
        """Laser ON: move a few ticks toward the goal pixel. Returns (event, needs_off_refine)."""
        ball, aim = cmd.ball, self.machine.aim
        if not on or spot is None or ball is None or aim is None or cmd.phase != POINT:
            return "", False
        if self.machine.config.refine_max <= 0:
            return "", False  # baseline: one-shot pointer aim, no correction at all
        gu, gv, final = self._servo_goal(ball)
        eu, ev = gu - spot[0], gv - spot[1]
        if self.train and not final:
            self._goal_frames += 1
            if (eu * eu + ev * ev) ** 0.5 <= 0.5 * ball.r or self._goal_frames >= TRAIN_GOAL_FRAMES:
                self._goal, self._goal_frames = self._goal + 1, 0
                self.machine.hold = self._goal < len(TRAIN_GOALS)
                return f"goal{self._goal}", False
        elif (eu * eu + ev * ev) ** 0.5 <= SERVO_TOL_RATIO * ball.r:
            self._servo_prev = None
            return "", False
        pointer = self.machine.pointer
        want, got = pointer.to_ticks(gu, gv, ball.r), pointer.to_ticks(spot[0], spot[1], ball.r)
        step = [want[0] - got[0], want[1] - got[1]]
        # B: measured response of this target (binding tilt moves the spot less than the map says)
        prev = self._servo_prev
        if prev is not None:
            for axis, (d_tick, d_px, err_px) in enumerate(((aim[0] - prev[0], spot[0] - prev[2], eu),
                                                         (aim[1] - prev[1], spot[1] - prev[3], ev))):
                if abs(d_tick) >= 2:
                    measured = d_px / d_tick
                    model = (err_px / step[axis]) if abs(step[axis]) > 1e-6 else None
                    if model and measured * model > 0 and 0.2 <= measured / model <= 5:
                        old = self._gain[axis]
                        self._gain[axis] = measured if old is None else 0.5 * old + 0.5 * measured
            for axis, err_px in enumerate((eu, ev)):
                if self._gain[axis]:
                    step[axis] = err_px / self._gain[axis]
        if max(abs(step[0]), abs(step[1])) > SERVO_BIG_TICKS and final and not self._palm(ball):
            return "", True  # far off: the laser-OFF refine handles it
        # held ball (--palm): small ON steps only; rig 16:0x refines chased a static spot 53 ticks away
        step = [max(-SERVO_MAX_TICKS, min(SERVO_MAX_TICKS, SERVO_GAIN * x)) for x in step]
        if abs(step[0]) < 0.5 and abs(step[1]) < 0.5:
            return "", False
        target = (aim[0] + step[0], aim[1] + step[1])
        moved = self.machine.servo(target)
        if moved is None or (abs(moved[0] - aim[0]) < 0.5 and abs(moved[1] - aim[1]) < 0.5):
            return "", False   # pinned at a limit: nothing to move
        self._servo_prev = (aim[0], aim[1], spot[0], spot[1])
        self.rig.move(dict(zip(LASER_AXES, moved)))  # laser stays ON: small step only
        self._moved_at = self.clock()
        self._servos += 1
        return f"servo({step[0]:+.0f},{step[1]:+.0f})", False

    def _learn(self, cmd, spot):
        """Add one sample per aim: the observed spot pixel and the ticks that put it there.

        Spots within SPOT_LEARN_RATIO x radius of the ball lie at about the ball's depth,
        so every correction and probe (not only the final hit) teaches the pointer.
        """
        learner = self.search.pose.learner if self.search is not None else self.learner
        ball, aim = cmd.ball, self.machine.aim
        if learner is None or spot is None or ball is None or aim is None or cmd.phase != POINT:
            return ""
        key = (cmd.role, round(aim[0], 1), round(aim[1], 1))
        if key == self._learned_aim:
            return ""
        if ((spot[0] - ball.u) ** 2 + (spot[1] - ball.v) ** 2) ** 0.5 > SPOT_LEARN_RATIO * ball.r:
            return ""
        if palm_lift(ball, getattr(self.machine.pointer, "pose", "center")) > 0:
            return ""   # a held ball is off the table: keep the table map clean
        self.machine.pointer = learner.add((spot[0], spot[1], ball.r, aim[0], aim[1]))
        if self.search is not None:
            self.search.pose.pointer = self.machine.pointer
        self._learned_aim = key
        return f"learn{len(self.machine.pointer.samples)}"

    def _probe_step(self, spot_measured, spot, cmd, learned):
        """TRAIN: after the first learned spot of a target, visit PROBES around that aim."""
        if not self.train or cmd.phase != POINT or self.machine.aim is None:
            return ""
        if self._probe is None or self._probe[0] != cmd.role:
            if not learned:
                return ""
            self._probe = (cmd.role, self.machine.aim, 0)
            self._probe_miss = 0
        role, base, index = self._probe
        if index >= len(PROBES):
            return ""
        if not learned:
            # advance when the spot was measured but gave no sample (missing or too far from the ball)
            if spot_measured:
                self._probe_miss += 1
            if self._probe_miss < (1 if spot is not None else HUNT_AFTER):
                return ""
        ball, pointer = cmd.ball, self.machine.pointer
        if ball is None:
            return ""
        center = pointer.to_ticks(ball.u, ball.v, ball.r)
        while index < len(PROBES):
            du, dv = PROBES[index]
            index += 1
            self._probe = (role, base, index)
            off = pointer.to_ticks(ball.u + du * ball.r, ball.v + dv * ball.r, ball.r)
            aim = self.machine.nudge(self.clock(), (base[0] + off[0] - center[0], base[1] + off[1] - center[1]),
                                     f"probe{index}")
            if aim is not None:
                self.interlock.update(False, False, False)  # OFF before any motion
                self.interlock.new_target()
                self.rig.move(dict(zip(LASER_AXES, aim)), approach=self._approach())
                self.off_ref = None
                self.machine.arrived(self.clock())
                self._probe_miss = 0
                return f"probe{index}({du:+d}r,{dv:+d}r)"
        return ""

    @property
    def probing(self):
        return self.train and self._probe is not None and self._probe[2] < len(PROBES)

    def _search_step(self, now, cmd):
        """Advance to the next camera pose when nothing usable was seen for look_s."""
        search = self.search
        if search.since is None or self.machine.phase not in (WAIT, CONFIRM):
            search.since = now
            return
        if cmd.event == "outside_workspace" and getattr(self.machine, "rejected_aim", None) is not None:
            pan, tilt = self.machine.rejected_aim
            lim = self.limits
            self.log(f"ball seen at pose {search.pose.name} but beyond laser reach: needs pan {pan:.0f} "
                     f"(limits {lim['laser_pan'].min_tick}-{lim['laser_pan'].max_tick}), tilt {tilt:.0f} "
                     f"(limits {lim['laser_tilt'].min_tick}-{lim['laser_tilt'].max_tick})")
        if now - search.since < search.look_s or (cmd.ball is not None and cmd.event != "outside_workspace"):
            return
        self.interlock.update(False, False, False)  # OFF before any motion
        search.index = (search.index + 1) % len(search.poses)
        pose = search.pose
        self.rig.move(dict(pose.head))
        self._head_base, self._head_off = pose.head.get("head_pan"), 0
        self.machine.pointer, self.approach = pose.pointer, pose.approach
        POSE_NOW[0] = pose.name
        self.tracker = TargetTracker()
        if self.machine.phase == CONFIRM:
            self.machine._go(WAIT, now, "search_reset")
        search.moves += 1
        search.since = self.clock()
        search.ignore_until = self.clock() + search.settle_s
        cmd.event = (cmd.event + " " if cmd.event else "") + f"search:{pose.name}"

    def process(self, image, frame_ts):
        if self.search is not None and frame_ts < self.search.ignore_until:
            return  # camera tower just moved: drop shaken / stale frames
        if frame_ts < self._head_moved_at + SPOT_DELAY_S:
            # camera follow just turned: this frame was taken before the turn, but would be converted with
            # the new offset (the ball jumped ~17 px and re-tracked in 6 of 6 cases, log review 16:1x)
            return
        t0 = self.clock()
        if self._head_base is None:
            self._head_base = self.rig.current.get("head_pan")
        du = self._du()
        # pose-image coordinates (camera follow turned the camera du px worth)
        balls = [Ball(b.u - du, b.v, b.r, b.score) for b in (Ball.from_box(box) for box in self.detect(image))]
        roles = self.tracker.update(balls)
        want = self.machine.role
        if want and self._done and want in roles and self._is_done(roles[want]):
            # the tracker gave this role to a ball already done (seen again from another pose): take
            # the nearest ball that is not done instead
            fresh = [b for b in balls if not self._is_done(b)]
            if fresh:
                roles = {k: v for k, v in roles.items() if k != want}
                roles[want] = max(fresh, key=lambda b: b.r)
                self.tracker.last[want] = roles[want]
            else:
                roles = {k: v for k, v in roles.items() if k != want}
        if want and want not in roles and self.machine.index > 0 and len(balls) == 1 and not self._is_done(balls[0]):
            # L3 with camera search (student 2026-12-15 03:3x: one ball in view, one outside): a lone
            # ball that is not a target already done is the next target.
            roles = {want: balls[0]}
            self.tracker.last[want] = balls[0]
        roles = self._keep_target(roles, balls, want)
        laser_was_on_since = self.interlock.on_since
        cmd = self.machine.step(t0, roles, frame_ts)
        persons = [p for p in (getattr(self.detect, "persons", None) or []) if person_in_path(p, cmd.ball)] \
            if self.person_guard else []
        if persons and cmd.laser_wanted:
            # Safety (AGENTS 8-C, rig 2026-12-15 12:2x: a friend's hand drew the laser): no laser while
            # YOLO sees a person anywhere in the frame.
            cmd.laser_wanted = False
            cmd.event = (cmd.event + " " if cmd.event else "") + "person_in_view"
        if cmd.take_off_ref:
            # Taken after arrival + settle while the laser is OFF (state machine order).
            self.off_ref = image.copy() if not self.interlock.on else None
            self.off_ball = cmd.ball
            self.off_full = (self.off_ref, self.full.copy()) \
                if HIRES_SPOT[0] and self.off_ref is not None and self.full is not None else None
        if cmd.move_to is not None or cmd.go_home:
            self.interlock.update(False, False, False)  # OFF before any motion
            if cmd.go_home:
                self.rig.home(LASER_AXES)
            else:
                self.rig.move(dict(zip(LASER_AXES, cmd.move_to)), approach=self._approach())
            self.off_ref = None
            self.machine.arrived(self.clock())
            if "track_settle" in cmd.event:
                self.interlock.new_target()  # like a refine: each ON stretch between OFF moves has its budget
        elif cmd.track_to is not None:
            # rolling ball: laser stays ON, step <= track_max_ticks (student 2026-12-15 13:2x). The OFF
            # reference no longer matches the scene, so no spot is measured until the roll settles.
            self.rig.move(dict(zip(LASER_AXES, cmd.track_to)))
            self.off_ref = None
            self._moved_at = self.clock()
            self._servo_prev = None
        on, reason = self.interlock.update(
            cmd.laser_wanted, self.in_workspace(cmd.aim), self.machine.phase == POINT)
        if cmd.role != getattr(self, "_budget_role", cmd.role) and not on:
            self.interlock.new_target()  # per-target ON budget, refilled once the laser is OFF
        self._budget_role = cmd.role

        spot_measured = (cmd.ball is not None and self.off_ref is not None and laser_was_on_since is not None
                         and frame_ts >= laser_was_on_since + SPOT_DELAY_S and cmd.phase == POINT
                         and (self._moved_at is None or frame_ts >= self._moved_at + SPOT_DELAY_S))
        if spot_measured and scene_changed(self.off_ref, image, [self._img(b) for b in (cmd.ball, self.off_ball) if b]):
            # someone moved in front of the camera: ON/OFF difference is not the laser (rig 12:2x: hand)
            spot_measured = False
            frac = scene_fraction(self.off_ref, image, [self._img(b) for b in (cmd.ball, self.off_ball) if b])
            cmd.event = (cmd.event + " " if cmd.event else "") + f"scene_changed({100 * frac:.1f}%)"
            if self.snapshot is not None and not self._scene_snapped:
                self._scene_snapped = True   # rig 13:5x: what changes around the ball (one pair per run)
                self.snapshot(f"scene-t{t0 - self.start:.1f}", self.off_ref, image)
        spot = None
        if spot_measured and HIRES_SPOT[0] and self.off_full and self.off_full[0] is self.off_ref and not self._head_off:
            spot = measure_spot_hires(self.off_full[1], self.full, cmd.ball)
            if spot is not None:
                cmd.event = (cmd.event + " " if cmd.event else "") + "hires"
                spot = (spot[0] + du, spot[1])   # to image px like the low-res pass (shifted back below)
        if spot is None and spot_measured:
            spot = self.spot(self.off_ref, image, self._img(cmd.ball))
        if spot is not None:
            spot = (spot[0] - du, spot[1])
        if spot_measured and spot is None and self.snapshot is not None and not self._snapped:
            self._snapped = True
            self.snapshot(f"unobserved-t{t0 - self.start:.1f}", self.off_ref, image)
        if spot is not None and cmd.ball is not None and getattr(self.machine.pointer, "on_floor", False) and \
                spot_too_far(spot, cmd.ball):
            cmd.event = (cmd.event + " " if cmd.event else "") + f"far_spot({spot[0]:.0f},{spot[1]:.0f})"
            spot = None
        static = self._static_check(cmd, spot)
        if static:
            spot = None
            cmd.event = (cmd.event + " " if cmd.event else "") + static
        err = ((spot[0] - cmd.ball.u) ** 2 + (spot[1] - cmd.ball.v) ** 2) ** 0.5 if spot else None
        if err is not None and err <= 0.5 * cmd.ball.r and cmd.phase == POINT:
            self._hit_seen = True
        if not self.train:
            # Rig 2026-12-15 13:4x L3: A converged 0.67 -> 0.52 r when its 5 s dwell ended (0.8 s frames
            # under low voltage). The dwell now waits for one measured hit, up to HOLD_FOR_HIT_S more.
            m = self.machine
            m.hold = (m.phase == POINT and not self._hit_seen
                      and t0 - m.since < m.config.dwell_s + HOLD_FOR_HIT_S[0])
        if self.search is not None:
            self._search_step(t0, cmd)
        if cmd.event and ("next_target" in cmd.event or "dwell_done" in cmd.event) and self.machine.aimed_ball:
            self._done.append((self._pose_name(), self.machine.aimed_ball))
        if cmd.event and ("confirmed" in cmd.event or "track_settle" in cmd.event):
            # a new place (re-confirmed, or a roll that stopped): per-target search state starts over
            # (rig 2026-12-15 14:0x TRAIN: after a roll the old peek start and "spot seen" were kept,
            # so no peek/hunt ran at the new place, or the peek walked from the old aim)
            self._hunt, self._miss, self._spot_seen = None, 0, False
            self._probe, self._probe_miss = None, 0
            self._last_obs, self._stuck = None, 0
            self._servo_prev, self._gain, self._moved_at = None, [None, None], None
            self._goal, self._goal_frames, self._servos = 0, 0, 0
            self._peek = None
            self._hit_seen = False
            self.machine.hold = self.train
        if spot is not None and cmd.phase == POINT:
            self._spot_seen = True   # any observation for this target (servo frames included)
        stuck = self._stuck_check(cmd, spot)
        learned = "" if stuck or self._head_off else self._learn(cmd, spot)   # learn only at the pose itself
        if stuck:
            cmd.event = (cmd.event + " " if cmd.event else "") + stuck
        ball = cmd.ball
        shot = self.machine.refines + self._servos  # 0 = one-shot pointer aim (baseline); >0 = after corrections
        current = dict(self.rig.current)
        phase = self.machine.phase  # phase when this frame was taken (before a refine move)
        probed = ""
        refined = None
        unstick = bool(stuck and spot)
        if unstick:
            # unstick: laser OFF, re-approach the same aim from farther / from below
            refined = self.machine.nudge(self.clock(), self.machine.aim, "unstick")
        servoed, big = ("", False) if refined is not None else self._servo_step(cmd, spot, on)
        if servoed:
            cmd.event = (cmd.event + " " if cmd.event else "") + servoed
        elif spot and big and refined is None:
            refined = self.machine.refine(self.clock(), spot, ball)
        if refined is not None:
            self.interlock.update(False, False, False)  # OFF before any motion
            self.interlock.new_target()  # each ON stretch between corrections gets its own 5 s budget
            self._servo_prev, self._gain = None, [None, None]
            approach = self._approach()
            if approach and self.machine.refines >= 3 and not self._stuck:  # binding tilt: approach from farther away
                approach = {axis: 2.5 * ticks for axis, ticks in approach.items()}
            self.rig.move(dict(zip(LASER_AXES, refined)), approach=approach)
            self.off_ref = None
            self.machine.arrived(self.clock())
            label = "unstick" if unstick else f"refine{self.machine.refines}"
            cmd.event = (cmd.event + " " if cmd.event else "") + label
        if probed:
            cmd.event = (cmd.event + " " if cmd.event else "") + probed
        if refined is None and not servoed:
            hunted = self._hunt_step(spot_measured, spot, cmd)
            if hunted:
                cmd.event = (cmd.event + " " if cmd.event else "") + hunted
        if learned:
            cmd.event = (cmd.event + " " if cmd.event else "") + learned
        followed = self._head_follow(cmd)
        if followed:
            cmd.event = (cmd.event + " " if cmd.event else "") + followed
        self.writer.writerow({
            "t": f"{t0 - self.start:.4f}", "tick": self.tick, "frame_ts": f"{frame_ts - self.start:.4f}",
            "u_px": f"{ball.u:.1f}" if ball else "", "v_px": f"{ball.v:.1f}" if ball else "",
            "r_px": f"{ball.r:.1f}" if ball else "", "detected": int(ball is not None), "n_balls": len(balls),
            "role": cmd.role or "", "phase": phase, "event": cmd.event,
            "aim_pan_tick": f"{cmd.aim[0]:.1f}" if cmd.aim else "", "aim_tilt_tick": f"{cmd.aim[1]:.1f}" if cmd.aim else "",
            "pan_tick": current.get("laser_pan", ""), "tilt_tick": current.get("laser_tilt", ""),
            "head_pan_tick": current.get("head_pan", ""), "head_tilt_tick": current.get("head_tilt", ""),
            "laser_on": int(on), "laser_reason": reason, "armed": int(self.interlock.armed),
            "throttled": "" if self.interlock.throttled is None else hex(self.interlock.throttled),
            "proc_ms": f"{(self.clock() - t0) * 1000:.1f}",
            "spot_measured": int(spot_measured), "spot_found": int(spot is not None),
            "spot_u_px": f"{spot[0]:.1f}" if spot else "", "spot_v_px": f"{spot[1]:.1f}" if spot else "",
            "err_px": f"{err:.2f}" if err is not None else "",
            "err_ratio": f"{err / ball.r:.3f}" if err is not None and ball.r > 0 else "",
            "shot": shot,
            "pose": self.search.pose.name if self.search is not None else "",
        })
        if cmd.event:
            self.log(f"[{t0 - self.start:7.2f}s] {cmd.event} -> {self.machine.phase} laser={reason}")
        if self.view is not None:
            if err is not None and ball is not None and ball.r > 0:
                status = f"spot err {err / ball.r:.2f} r" + ("  HIT" if err <= 0.5 * ball.r else "")
            elif spot_measured:
                status = "spot not in view"
            else:
                status = cmd.event or ""
            try:
                self.view.publish(image, {"ball": self._img(ball), "others": [self._img(b) for b in balls if b is not ball],
                                          "spot": (spot[0] + du, spot[1]) if spot else None, "phase": phase, "laser_on": on, "status": status,
                                          "pose": self.search.pose.name if self.search is not None else ""},
                                  full=FULL_FRAME[0])
            except Exception as exc:  # the view must never stop the demo
                self.log(f"view error: {exc}")
                self.view = None
        self.tick += 1


def keyboard(interlock, stop, stream=sys.stdin):
    """a = arm, x = disarm, q = quit (each followed by Enter)."""
    for line in stream:
        key = line.strip().lower()
        if key == "a":
            interlock.arm()
            print("ARMED (laser may turn ON when every condition holds)", flush=True)
        elif key == "x":
            interlock.disarm()
            print("DISARMED (laser OFF)", flush=True)
        elif key == "q":
            stop.set()
            return


def git_revision():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              timeout=2).stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--csi", action="store_true", help="Pi camera")
    src.add_argument("--video", type=Path, help="recorded video (dry runs)")
    p.add_argument("--video-fps", type=float, default=10.0)
    p.add_argument("--scenario", choices=sorted(SCENARIOS), required=True)
    p.add_argument("--search-poses", default=None,
                   help="camera search, e.g. center,left,right: loads configs/pointer-<pose>.json for each")
    p.add_argument("--search-look-s", type=float, default=1.5, help="seconds to look at each pose")
    p.add_argument("--pointer", type=Path, default=None, help="configs/pointer-<pose>.json from calib_capture")
    p.add_argument("--limits", type=Path, default=DEFAULT_LIMITS_PATH)
    p.add_argument("--profile", type=Path, default=Path("configs/pi3-first.json"))
    p.add_argument("--dwell-s", type=float, default=4.0)
    p.add_argument("--duration-s", type=float, default=60.0)
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--dry-run", action="store_true", help="fake PCA9685 bus and fake laser")
    p.add_argument("--refine-max", type=int, default=8,
                   help="spot-based corrections after the one-shot aim; 0 = one-shot only (baseline)")
    p.add_argument("--no-learn", action="store_true",
                   help="do not learn from hits (baseline runs); default learns and saves configs/learned-<pose>.json")
    p.add_argument("--hires-spot", action="store_true",
                   help="scenario 7 (far ball): look for the laser dot at camera size around the ball first")
    p.add_argument("--palm", action="store_true",
                   help="aim at a ball held up on a hand (center pose): table spot under it + lift; no learning")
    p.add_argument("--person-guard", action="store_true",
                   help="laser OFF while YOLO sees a person near or behind the ball (off by default)")
    p.add_argument("--view-port", type=int, default=8080,
                   help="live view on the Pi at 127.0.0.1:PORT (laptop: ssh -N -L 8080:127.0.0.1:8080 labpi); 0 = off")
    p.add_argument("--auto-arm", action="store_true", help="dry runs only: arm without a key press")
    p.add_argument("--hit-ratio", type=float, default=0.5,
                   help="ASSUMPTION pending student approval; logged in meta only, not used for control")
    args = p.parse_args(argv)
    if args.auto_arm and not args.dry_run:
        p.error("--auto-arm is allowed only with --dry-run")
    if (args.pointer is None) == (args.search_poses is None):
        p.error("give exactly one of --pointer or --search-poses")
    return args


def main(argv=None):
    args = parse_args(argv)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or Path("logs/raw") / f"demo-{args.scenario}-{stamp}{'-dry' if args.dry_run else ''}"
    try:
        limits = load_axis_limits(args.limits, axes=LASER_AXES)
    except LimitError as exc:
        sys.exit(f"Refusing to start: {exc}")
    try:
        head = load_axis_limits(args.limits, axes=HEAD_AXES)
    except LimitError as exc:
        head = {}
        print(f"WARNING camera tower not driven ({exc}); its PWM stays OFF", flush=True)
    search = None
    names = args.search_poses.split(",") if args.search_poses else [None]
    poses = []
    for spec in names:
        name, _, head_pan = (spec or "").partition(":")
        name = name or None
        path = args.pointer if name is None else Path("configs") / f"pointer-{name}.json"
        derived = False
        affine = None
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            affine = AffinePointer.from_json(data)
            # floor grid map of the same pose (tools.grid_sweep) replaces the single-depth affine base
            floor_path = Path("configs") / f"floor-{data['pose']}.json"
            if floor_path.exists():
                floor = json.loads(floor_path.read_text(encoding="utf-8"))
                data = {**data, **floor, "ball_r": data.get("ball_r", 20.0)}
                print(f"Pose {name or data['pose']}: floor map {floor_path} ({floor['pairs']} spots)", flush=True)
        elif (Path("configs") / f"floor-{name}.json").exists():
            data = json.loads((Path("configs") / f"floor-{name}.json").read_text(encoding="utf-8"))
            print(f"Pose {name}: floor map configs/floor-{name}.json ({data['pairs']} spots)", flush=True)
        elif head_pan and poses:
            data = derive_pose_pointer(poses[0], name, int(head_pan))
            derived = True
        else:
            sys.exit(f"Refusing to start: {path} not found; run tools.auto_aim first "
                     "(or give NAME:HEAD_PAN after a calibrated first pose to derive it)")
        held = data.get("head") or {axis: head[axis].home_tick for axis in head}
        if head_pan:
            held = {**held, "head_pan": int(head_pan)}
        if data.get("kind") == "floor":
            data = {**data, "contact": FLOOR_AIM_CONTACT}
        base = load_pointer(data)
        learner = None
        if not args.no_learn:
            # r0 = ball radius at calibration (auto_aim saves it); 20 px for older pointer files
            seed = ()
            if derived and poses[0].learner is not None:
                # carry the first pose's learned correction; pan shifted like the pointer
                d = int(head_pan) - poses[0].head["head_pan"]
                seed = [(u, v, r, pan + d, tilt) for u, v, r, pan, tilt in poses[0].learner.pointer.samples]
            learner = Learner(base, float(data.get("ball_r", 20.0)), Path("configs") / f"learned-{base.pose}.json", seed)
        pose = Pose(name or "fixed", held, learner.pointer if learner else base, data.get("approach"), learner)
        pose.affine = affine
        poses.append(pose)
        if derived:
            print(f"Pose {name}: no calibration; laser pan shifted by the camera turn "
                  f"({int(head_pan) - poses[0].head['head_pan']} ticks), servo + learning correct it", flush=True)
    if args.search_poses:
        if set(head) != set(HEAD_AXES):
            sys.exit("Refusing to start: camera search needs measured head_pan/head_tilt limits")
        search = Search(poses, look_s=args.search_look_s)
    pointer, pointer_json = poses[0].pointer, {"approach": poses[0].approach}
    out.mkdir(parents=True, exist_ok=False)
    detect, detector_meta = yolo_detector(args)

    bus = open_bus(args.dry_run)
    pca = PCA9685(bus)
    rig = ServoRig(pca, {**limits, **head})
    rig.one_axis_at_a_time = True  # lower peak servo current (Pi under-voltage)
    laser_out = open_laser(args.dry_run)
    throttle = read_throttled
    if args.dry_run:
        try:
            read_throttled()
        except Exception:
            throttle = lambda: 0  # noqa: E731 - no vcgencmd off the Pi
    interlock = LaserInterlock(laser_out, throttle_reader=throttle)
    machine = DemoMachine(MachineConfig(sequence=SCENARIOS[args.scenario], dwell_s=args.dwell_s, refine_max=args.refine_max,
                                        train=args.scenario == "TRAIN"),
                          pointer, lambda aim: False)
    meta = {"scenario": args.scenario, "refine_max": args.refine_max, "learn": not args.no_learn,
            "learned_samples_at_start": [len(q.pointer.samples) if q.learner else 0 for q in poses], "dry_run": args.dry_run, "git": git_revision(), "started": stamp,
            "pointer": pointer.to_json(), "approach": pointer_json.get("approach"),
            "search_poses": [{"name": q.name, "head": q.head, "pointer": q.pointer.to_json()} for q in poses] if search else None, "limits": {k: vars(v) for k, v in rig.limits.items()},
            "dwell_s": args.dwell_s, "hit_ratio_assumption": args.hit_ratio, "spot_delay_s": SPOT_DELAY_S,
            "machine": vars(machine.config), **detector_meta}
    (out / "meta.json").write_text(json.dumps(meta, indent=2, default=list), encoding="utf-8")

    def save_pair(name, off, on):
        import cv2

        cv2.imwrite(str(out / f"{name}-off.jpg"), off)
        cv2.imwrite(str(out / f"{name}-on.jpg"), on)

    stop = threading.Event()
    buffer = LatestFrame()
    watchdog = Watchdog(interlock)
    with (out / "demo.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, FIELDS)
        writer.writeheader()
        runner = Runner(detect=detect, rig=rig, interlock=interlock, machine=machine, limits=limits, writer=writer,
                        approach=pointer_json.get("approach"), search=search, snapshot=save_pair,
                        learner=poses[0].learner, train=args.scenario == "TRAIN")
        runner.person_guard = args.person_guard
        HIRES_SPOT[0] = args.hires_spot
        meta["hires_spot"] = args.hires_spot
        PALM[0] = args.palm
        meta["palm"] = args.palm
        if args.palm:
            machine.ball_ticks = palm_ticks
            machine.same_kind = lambda a, b: palm_same_kind(a, b, getattr(machine.pointer, "pose", "center"))
        if args.view_port:
            from src.control.live_view import LiveView
            runner.view = LiveView(args.view_port).start()
            if runner.view.shared:
                print(f"Live view: frames go to the page server already on port {args.view_port}", flush=True)
            else:
                print(f"Live view on 127.0.0.1:{args.view_port} (laptop: ssh -N -L {args.view_port}:127.0.0.1:"
                      f"{args.view_port} labpi, then http://localhost:{args.view_port})", flush=True)
        machine.in_workspace = runner.in_workspace
        machine.clamp = runner.clamp_aim
        capture = None
        try:
            pca.start()
            rig.home()  # both towers; unknown start position jumps once to home
            if head:
                rig.move(dict(poses[0].head))  # first pose (search) or the pose the pointer was fitted at
            watchdog.start()
            if args.auto_arm:
                interlock.arm()
            else:
                # Arm before the sequence starts: the 2026-12-15 01:17 run finished its whole
                # sequence in 7 s while still disarmed because the key came too late.
                answer = input("Beam path clear of people, you are beside the rig? Type ARM to start: ")
                if answer.strip() != "ARM":
                    raise KeyboardInterrupt
                interlock.arm()
                threading.Thread(target=keyboard, args=(interlock, stop), daemon=True).start()
                print("ARMED. x + Enter pauses (laser OFF), a + Enter resumes, q + Enter quits.", flush=True)
            capture = start_capture(args, buffer, stop)
            if args.csi:
                def grab_frame():
                    frame = buffer.get(timeout=3.0)
                    if frame is None:
                        raise RuntimeError("no camera frame")
                    return frame[0]
                POSE_FLICKER[0] = Path("configs") / "flicker-spots.json"
                FLICKER[:] = find_flicker(grab_frame)
                meta["flicker"] = list(FLICKER)
                (out / "meta.json").write_text(json.dumps(meta, indent=2, default=list), encoding="utf-8")
                if FLICKER:
                    print(f"Scene flicker (laser OFF) at {[(round(u), round(v)) for u, v in FLICKER]}: "
                          "spots there are ignored", flush=True)
            deadline = time.monotonic() + args.duration_s
            while not stop.is_set() and time.monotonic() < deadline and machine.phase != "done":
                try:
                    frame = buffer.get(timeout=0.3)
                except EOFError:
                    break
                if frame is None or not interlock.armed:
                    interlock.update(False, False, False)  # no fresh frame or disarmed -> OFF, sequence paused
                    continue
                runner.full = buffer.got_full
                runner.process(*frame)
        except KeyboardInterrupt:
            print("Interrupted", flush=True)
        finally:
            stop.set()
            interlock.close()
            if capture is not None:
                capture.join(timeout=3.0)  # let the camera close itself (no atexit 'Unable to stop preview')
            watchdog.stop()
            if runner.view is not None:
                runner.view.close()
            try:
                rig.home()
            except Exception as exc:  # still release below
                print(f"WARNING home failed: {exc}", flush=True)
            rig.release()
            if hasattr(laser_out, "close"):
                laser_out.close()
            print(f"Laser OFF, towers home, PWM OFF. Log: {out}", flush=True)
            if buffer.error:
                print(f"Input error: {buffer.error}", flush=True)
            if isinstance(laser_out, FakeLaser):
                print(f"(dry run) fake laser ON count: {laser_out.states.count('on')}", flush=True)


if __name__ == "__main__":
    main()
