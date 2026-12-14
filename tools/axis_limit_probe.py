"""Find one axis's safe tick range by 5-tick keyboard steps. STUDENT ONLY, beside the rig.

    python -m tools.axis_limit_probe --axis laser_pan --channel 0            # real
    python -m tools.axis_limit_probe --axis laser_pan --channel 0 --dry-run  # fake bus

Keys (then Enter):  +  step +5     -  step -5     h  mark current tick as home
                    s  STALL seen (buzz, strain, hits the frame, cable pulls)
                    q  quit without recording a limit
On s: limit = last normal tick backed off by 10 ticks toward the start; the
axis ramps there, its PWM turns OFF, the value is written to
configs/axis-limits.json and the probe stops (first stall ends the probe).
Run once per direction. Laser must be unplugged/OFF during probing.
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from hw.limits import (AXES, DEFAULT_LIMITS_PATH, PROBE_BACKOFF_TICKS, PROBE_STEP_TICKS, TICK_ENVELOPE,
                       TOWER_CHANNELS, tower_of)
from hw.pca9685 import PCA9685, open_bus


def update_limits(path, axis, **fields):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    entry = data.setdefault("axes", {}).setdefault(axis, {})
    entry.update(fields)
    entry["measured_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def probe(pca, axis, channel, start, keys, limits_path, out=print):
    low, high = TICK_ENVELOPE
    current, last_dir = start, 0
    pca.set_ticks(channel, current)
    out(f"{axis} CH{channel} at {current} ticks. Keys: + - h s q")
    try:
        for raw in keys:
            key = raw.strip().lower()
            if key in ("+", "-"):
                step = PROBE_STEP_TICKS if key == "+" else -PROBE_STEP_TICKS
                target = current + step
                if not low <= target <= high:
                    out(f"REFUSED {target}: outside envelope {low}..{high}")
                    continue
                current, last_dir = target, (1 if step > 0 else -1)
                pca.set_ticks(channel, current)
                out(f"{axis} -> {current}")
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
                update_limits(limits_path, axis, channel=channel, **{field: limit})
                out(f"STALL at {current}; last normal {last_ok}; {field} = {limit} recorded. Probe stopped.")
                return field, limit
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
