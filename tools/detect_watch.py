"""Camera-only detection watch (no servo, no laser): how YOLO and the colour check see the scene.

Per frame: strong YOLO boxes (>= profile confidence), weak boxes the colour confirmed, colour-only
boxes. Saves an annotated frame every --snap-s seconds and every colour-only frame (max 40) so false
detections can be inspected.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

import cv2


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seconds", type=float, default=600)
    p.add_argument("--profile", default="configs/pi3-first.json")
    p.add_argument("--snap-s", type=float, default=30)
    p.add_argument("--out", default=None)
    args = p.parse_args()

    from src.sensing.native_ncnn import NcnnBallDetector
    from src.sensing.observe import open_source, resize_for_detection
    from src.sensing.ball_color import COLOR_FRACTION, WEAK_CONF, color_boxes, color_fraction, tennis_mask

    profile = json.loads(Path(args.profile).read_text(encoding="utf-8"))
    yolo = NcnnBallDetector(Path(profile["weights"]), profile["imgsz"], WEAK_CONF, profile["threads"])
    strong = profile["confidence"]
    out = Path(args.out or f"logs/raw/detect-watch-{time.strftime('%Y%m%d-%H%M%S')}")
    out.mkdir(parents=True)
    counts = {"frames": 0, "strong": 0, "confirmed": 0, "color_only": 0, "none": 0}
    snaps = color_snaps = 0
    start = next_snap = time.monotonic()
    src = argparse.Namespace(demo=False, csi=True, usb=None, video=None)
    with open(out / "frames.csv", "w", newline="") as fh, open_source(src) as (_, frames):
        w = csv.writer(fh)
        w.writerow(["t", "source", "u", "v", "r", "yolo_score", "color_frac", "n_weak", "proc_ms"])
        for image in frames:
            t = time.monotonic() - start
            if t > args.seconds:
                break
            frame = resize_for_detection(image)
            t0 = time.monotonic()
            mask = tennis_mask(frame)
            boxes = yolo.detect_all(frame)
            strong_b = [b for b in boxes if b[4] >= strong]
            conf_b = [b for b in boxes if b[4] < strong and color_fraction(mask, b) >= COLOR_FRACTION]
            col_b = [] if (strong_b or conf_b) else color_boxes(mask)
            ms = (time.monotonic() - t0) * 1000
            if strong_b:
                kind, b = "strong", strong_b[0]
            elif conf_b:
                kind, b = "confirmed", conf_b[0]
            elif col_b:
                kind, b = "color_only", col_b[0]
            else:
                kind, b = "none", None
            counts["frames"] += 1
            counts[kind] += 1
            if b is not None:
                u, v, r = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, max(b[2] - b[0], b[3] - b[1]) / 2
                w.writerow([f"{t:.2f}", kind, f"{u:.1f}", f"{v:.1f}", f"{r:.1f}", f"{b[4]:.3f}",
                            f"{color_fraction(mask, b):.2f}", len(boxes), f"{ms:.0f}"])
            else:
                w.writerow([f"{t:.2f}", kind, "", "", "", "", "", len(boxes), f"{ms:.0f}"])
            snap = time.monotonic() >= next_snap or (kind == "color_only" and color_snaps < 40)
            if snap:
                img = frame.copy()
                for bb, col in [(x, (0, 255, 0)) for x in strong_b] + [(x, (0, 200, 255)) for x in conf_b] + \
                        [(x, (255, 0, 255)) for x in col_b]:
                    cv2.rectangle(img, (int(bb[0]), int(bb[1])), (int(bb[2]), int(bb[3])), col, 1)
                cv2.imwrite(str(out / f"{kind}-t{t:06.1f}.jpg"), img)
                if kind == "color_only":
                    color_snaps += 1
                if time.monotonic() >= next_snap:
                    next_snap += args.snap_s
                    snaps += 1
            if counts["frames"] % 50 == 0:
                print(f"t={t:.0f}s {counts}", flush=True)
    (out / "summary.json").write_text(json.dumps(counts, indent=2))
    print("DONE", counts, out, flush=True)


if __name__ == "__main__":
    main()
