"""Recheck existing offline inputs in still-photo then video order; no actuation."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import shutil
import subprocess
import sys

from tools.check_continuous_preview import center, outcome, read_rows


def run_comparison(source, out, profile, image=False):
    subprocess.run([
        sys.executable, "-m", "src.sensing.compare_detectors",
        "--image" if image else "--video", str(source),
        "--profile", str(profile), "--out", str(out),
    ], check=True)
    rows = read_rows(out / "comparison.csv")
    if [int(row["tick"]) for row in rows] != list(range(len(rows))):
        raise ValueError("Frame numbers are not consecutive")
    for row in rows:
        for detector in ("hsv", "yolo"):
            center(row, detector)
    return rows


def classify(row, label):
    return {detector: outcome(center(row, detector), label) for detector in ("hsv", "yolo")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=Path("logs/raw/yolo-inputs"))
    parser.add_argument("--fixture", type=Path, default=Path("logs/raw/continuous-fixture"))
    parser.add_argument("--profile", type=Path, default=Path("configs/pi3-first.json"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    result = {"scope": "offline recognition only; existing data, no hardware or optical simulation"}

    # Stage 1: previously labeled still photographs, not independent temporal trials.
    samples = json.loads(Path("tests/fixtures/tennis-screening.json").read_text())
    stills = []
    for sample in samples:
        if sample["split"] != "check" or sample["ball"] is None:
            continue
        out = args.out / Path(sample["file"]).stem
        rows = run_comparison(args.inputs / sample["file"], out, args.profile, image=True)
        if len(rows) != 1:
            raise ValueError("A still image must produce exactly one row")
        u, v, diameter = sample["ball"]
        label = dict(present="1", u_px=u, v_px=v, diameter_px=diameter)
        stills.append({"input": sample["file"], **classify(rows[0], label)})
    result["still_photos"] = stills

    # Stage 2: identical labeled synthetic frames; no kinematics are modeled.
    rows = run_comparison(args.fixture / "continuous.avi", args.out / "synthetic", args.profile)
    truth = read_rows(args.fixture / "truth.csv")
    by_condition = defaultdict(lambda: defaultdict(Counter))
    for row, label in zip(rows, truth, strict=True):
        if row["tick"] != label["tick"]:
            raise ValueError("Prediction/label frame mismatch")
        for detector, status in classify(row, label).items():
            by_condition[label["condition"]][detector][status] += 1
    result["synthetic_frames"] = len(rows)
    result["synthetic_by_condition"] = by_condition

    # Stage 3: only five annotated frames in an existing public sports clip.
    rows = run_comparison(args.inputs / "public-match.mp4", args.out / "public-match", args.profile)
    samples = json.loads(Path("tests/fixtures/tennis-match-samples.json").read_text())
    checked = []
    for sample in samples:
        u, v, diameter = sample["ball"]
        label = dict(present="1", u_px=u, v_px=v, diameter_px=diameter)
        checked.append({"frame": sample["frame"], **classify(rows[sample["frame"]], label)})
    result["public_frames"] = len(rows)
    result["public_labeled_subset"] = checked
    (args.out / "results.json").write_text(json.dumps(result, indent=2) + "\n")

    # Export compact numeric evidence; private captures and previews stay local.
    evidence = args.out / "evidence"
    evidence.mkdir()
    for folder in args.out.iterdir():
        if folder.is_dir() and (folder / "comparison.csv").exists():
            for name in ("comparison.csv", "summary.json"):
                shutil.copyfile(folder / name, evidence / f"{folder.name}-{name}")
    shutil.copyfile(args.out / "results.json", evidence / "results.json")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
