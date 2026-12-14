#!/usr/bin/env python3
"""Score demo_run logs: per-run table and mean +- sd across runs (n >= 3).

Hit = an ON frame (measured after the OFF reference) whose laser spot lies
within --hit-ratio x ball radius of the YOLO ball center. --hit-ratio 0.5 is
an assumption until the student approves it (logs/experiments pre-registration).
Unobserved = measured ON frame with no unique spot found; it is NOT a hit and
is reported separately. Only logs that pass tools/check_demo_log.py are scored.
"""

import argparse
import csv
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_demo_log import check  # noqa: E402


def score(path, hit_ratio):
    with open(path, newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    measured = [r for r in rows if r.get("spot_measured") == "1"]
    found = [r for r in measured if r.get("spot_found") == "1"]
    ratios = [float(r["err_ratio"]) for r in found if r["err_ratio"]]
    hits = sum(ratio <= hit_ratio for ratio in ratios)
    t = [float(r["t"]) for r in rows]
    reacq, lost_at = [], None
    for r in rows:
        if r["event"] in ("lost", "lost_settle") and lost_at is None:
            lost_at = float(r["t"])
        elif r["event"] == "point" and lost_at is not None:
            reacq.append(float(r["t"]) - lost_at)
            lost_at = None
    return {
        "run": Path(path).parent.name,
        "frames": len(rows),
        "fps": (len(rows) - 1) / (t[-1] - t[0]) if len(rows) > 1 and t[-1] > t[0] else 0.0,
        "proc_ms": statistics.mean(float(r["proc_ms"]) for r in rows) if rows else 0.0,
        "detected": sum(r["detected"] == "1" for r in rows),
        "on_measured": len(measured),
        "unobserved": len(measured) - len(found),
        "hits": hits,
        "hit_rate": hits / len(measured) if measured else float("nan"),
        "err_ratio_mean": statistics.mean(ratios) if ratios else float("nan"),
        "reacquire_s": statistics.mean(reacq) if reacq else float("nan"),
        "reacquire_n": len(reacq),
    }


def mean_sd(values):
    values = [v for v in values if v == v]
    if not values:
        return "n/a"
    if len(values) == 1:
        return f"{values[0]:.3f} (n=1)"
    return f"{statistics.mean(values):.3f} +- {statistics.stdev(values):.3f} (n={len(values)})"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("logs", nargs="+", help="demo.csv files")
    p.add_argument("--hit-ratio", type=float, default=0.5)
    args = p.parse_args(argv)
    results = []
    for path in args.logs:
        problems, _ = check(path)
        if problems:
            print(f"VOID (not scored) {path}: {problems[0]}")
            continue
        results.append(score(path, args.hit_ratio))
    if not results:
        return 1
    keys = list(results[0])
    print("| " + " | ".join(keys) + " |")
    print("|" + "---|" * len(keys))
    for r in results:
        print("| " + " | ".join(f"{v:.3f}" if isinstance(v, float) else str(v) for k, v in r.items()) + " |")
    print()
    for key in ("hit_rate", "err_ratio_mean", "reacquire_s", "fps", "proc_ms"):
        print(f"{key}: {mean_sd([r[key] for r in results])}")
    print(f"hit criterion: err <= {args.hit_ratio} x radius (assumption unless approved)")
    if len(results) < 3:
        print("NOTE n < 3: exploratory only, not a reportable result (AGENTS.md 4-2)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
