"""Find one axis's safe tick range by 5-tick keyboard steps. STUDENT ONLY, beside the rig.

    python -m tools.axis_limit_probe --axis laser_pan --channel 0            # real
    python -m tools.axis_limit_probe --axis laser_pan --channel 0 --dry-run  # fake bus

Keys (then Enter):  +  step +5     -  step -5     +4 / -4  four 5-tick steps, 0.1 s apart
                    m  ramp to the middle of this axis's recorded min/max (both needed)
                    h  mark current tick as home
                    s  STALL seen (buzz, strain, hits the frame, cable pulls)
                    e  no stall, but the envelope refused the next step: record the
                       current tick as this direction's limit (no back-off)
                    c  no stall, but enough range: record the current tick as a limit
                       (above the start -> max, below -> min; student's choice, no back-off)
                    q  quit without recording a limit
Use +N only in the free middle range; near a limit go back to single steps.
On s: limit = last normal tick backed off by 10 ticks toward the start; the
axis ramps there, its PWM turns OFF, the value is written to
configs/axis-limits.json and the probe stops (first stall ends the probe).
Run once per direction. Laser must be unplugged/OFF during probing.
"""

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from hw.limits import (AXES, DEFAULT_LIMITS_PATH, PROBE_BACKOFF_TICKS, PROBE_STEP_TICKS, TICK_ENVELOPE,
                       TOWER_CHANNELS, tower_of)
from hw.pca9685 import PCA9685, open_bus

MAX_REPEAT = 10
STEP_PAUSE_S = 0.1
MOVE = re.compile(r"^([+-])(\d*)$")


def update_limits(path, axis, **fields):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    entry = data.setdefault("axes", {}).setdefault(axis, {})
    entry.update(fields)
    entry["measured_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def recorded(limits_path, axis):
    entry = json.loads(Path(limits_path).read_text(encoding="utf-8")).get("axes", {}).get(axis, {})
    return entry.get("min_tick"), entry.get("max_tick")


def probe(pca, axis, channel, start, keys, limits_path, out=print, sleep=time.sleep):
    low, high = TICK_ENVELOPE
    current, last_dir = start, 0
    pca.set_ticks(channel, current)
    out(f"{axis} CH{channel} at {current} ticks. Keys: + - h s q")
    try:
        for raw in keys:
            key = raw.strip().lower()
            move = MOVE.match(key)
            if move:
                count = int(move.group(2) or 1)
                if not 1 <= count <= MAX_REPEAT:
                    out(f"Use 1..{MAX_REPEAT} steps")
                    continue
                direction = 1 if move.group(1) == "+" else -1
                for index in range(count):
                    target = current + direction * PROBE_STEP_TICKS
                    if not low <= target <= high:
                        out(f"REFUSED {target}: outside envelope {low}..{high}")
                        break
                    if index:
                        sleep(STEP_PAUSE_S)
                    current, last_dir = target, direction
                    pca.set_ticks(channel, current)
                out(f"{axis} -> {current}")
            elif key == "m":
                lo, hi = recorded(limits_path, axis)
                if lo is None or hi is None:
                    out("Record both min_tick and max_tick first (one stall run per direction).")
                    continue
                middle = (lo + hi) // 2
                direction = 1 if middle > current else -1
                while current != middle:
                    current += direction * min(PROBE_STEP_TICKS, abs(middle - current))
                    pca.set_ticks(channel, current)
                    sleep(STEP_PAUSE_S)
                last_dir = 0
                out(f"{axis} -> {current} (middle of {lo}..{hi}); adjust with + / -, then h")
            elif key == "h":
                update_limits(limits_path, axis, channel=channel, home_tick=current)
                out(f"home_tick = {current} recorded")
            elif key == "s":
                if last_dir == 0:
                    out("No step taken yet; stall at the start position. Power off and inspect. Nothing recorded.")
                    return None
                last_ok = current - last_dir * PROBE_STEP_TICKS
                limit = last_ok - last_dir * PROBE_BACKOFF_TICKS
                for value in range(current, limit, -last_dir * PROBE_STEP_TICKS):  # ramp back
                    pca.set_ticks(channel, value)
                pca.set_ticks(channel, limit)
                field = "max_tick" if last_dir > 0 else "min_tick"
                source = "max_source" if last_dir > 0 else "min_source"
                update_limits(limits_path, axis, channel=channel, **{field: limit, source: f"stall at {current}"})
                out(f"STALL at {current}; last normal {last_ok}; {field} = {limit} recorded. Probe stopped.")
                return field, limit
            elif key == "e":
                if last_dir == 0 or low <= current + last_dir * PROBE_STEP_TICKS <= high:
                    out("e is only for the envelope edge (the next step must be REFUSED). Use s for a stall.")
                    continue
                field = "max_tick" if last_dir > 0 else "min_tick"
                source = "max_source" if last_dir > 0 else "min_source"
                update_limits(limits_path, axis, channel=channel, **{field: current, source: "envelope, no stall"})
                out(f"{field} = {current} recorded (envelope edge, no stall). Probe stopped.")
                return field, current
            elif key == "c":
                # Side from position relative to the start, not the last key: stepping
                # back one tick before c must not flip a max into a min.
                if current == start:
                    out("Move away from the start position first, then c.")
                    continue
                side = 1 if current > start else -1
                field = "max_tick" if side > 0 else "min_tick"
                source = "max_source" if side > 0 else "min_source"
                update_limits(limits_path, axis, channel=channel, **{field: current, source: "student choice, no stall"})
                out(f"{field} = {current} recorded (chosen range, no stall). Probe stopped.")
                return field, current
            elif key == "q":
                out("Quit; no limit recorded.")
                return None
            elif key:
                out("Unknown key. Use + - h s q")
    finally:
        pca.off(channel)
        out(f"CH{channel} PWM OFF")
    return None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--axis", choices=AXES, required=True)
    p.add_argument("--channel", type=int, required=True)
    p.add_argument("--start", type=int, default=307)
    p.add_argument("--limits", type=Path, default=DEFAULT_LIMITS_PATH)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    if args.channel not in TOWER_CHANNELS[tower_of(args.axis)]:
        p.error(f"{args.axis} must use channel {TOWER_CHANNELS[tower_of(args.axis)]}")
    if not TICK_ENVELOPE[0] <= args.start <= TICK_ENVELOPE[1]:
        p.error("start outside envelope")
    pca = PCA9685(open_bus(args.dry_run))
    try:
        pca.start()
        probe(pca, args.axis, args.channel, args.start, sys.stdin, args.limits)
    finally:
        pca.all_off()


if __name__ == "__main__":
    main()
