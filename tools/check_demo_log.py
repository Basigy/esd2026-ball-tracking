#!/usr/bin/env python3
"""Integrity check for variable-rate demo logs (src.control.demo_run).

The vision loop runs at whatever rate YOLO allows, so tools/check_log.py's
fixed-rate test does not apply (AGENTS.md 8-C). This checks instead:
  1. required columns exist
  2. tick advances by exactly one per row
  3. t strictly increases and frame_ts never repeats or goes back
  4. detected rows have numeric u/v/r; laser_on is 0/1
  5. laser never ON in a row whose phase is not 'point'
Exit 0 = PASS, 1 = VOID. Standard library only.
"""

import argparse
import csv
import sys

REQUIRED = ("t", "tick", "frame_ts", "u_px", "v_px", "r_px", "detected", "phase", "laser_on", "proc_ms")


def check(path):
    problems = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        if missing:
            return [f"missing columns {missing}"], 0
        rows = list(reader)
    if len(rows) < 2:
        return [f"only {len(rows)} rows"], len(rows)
    prev = None
    for i, row in enumerate(rows, start=2):
        try:
            t, tick, ts = float(row["t"]), int(row["tick"]), float(row["frame_ts"])
            laser = int(row["laser_on"])
        except ValueError:
            problems.append(f"line {i}: non-numeric t/tick/frame_ts/laser_on")
            continue
        if laser not in (0, 1):
            problems.append(f"line {i}: laser_on={laser}")
        if laser and row["phase"] != "point":
            problems.append(f"line {i}: laser ON in phase {row['phase']}")
        if row["detected"] == "1":
            try:
                [float(row[c]) for c in ("u_px", "v_px", "r_px")]
            except ValueError:
                problems.append(f"line {i}: detected without numeric u/v/r")
        if prev:
            if tick != prev[1] + 1:
                problems.append(f"line {i}: tick {prev[1]} -> {tick}")
            if t <= prev[0]:
                problems.append(f"line {i}: t does not increase")
            if ts <= prev[2]:
                problems.append(f"line {i}: frame_ts repeated or backwards")
        prev = (t, tick, ts)
    return problems, len(rows)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("logs", nargs="+")
    args = p.parse_args(argv)
    status = 0
    for path in args.logs:
        problems, n = check(path)
        if problems:
            status = 1
            print(f"VOID  {path}: {len(problems)} problem(s) in {n} rows; first: {problems[0]}")
        else:
            print(f"PASS  {path}: {n} rows")
    return status


if __name__ == "__main__":
    sys.exit(main())
