"""Render a labeled offline video for detector and logging regression checks."""

import argparse
import csv
from pathlib import Path

import cv2
import numpy as np


WIDTH, HEIGHT, FPS = 320, 180, 30
SEGMENTS = (
    ("empty", 20),
    ("moving", 30),
    ("hidden", 20),
    ("return", 30),
    ("distractor", 20),
    ("dim", 30),
    ("blur", 30),
)


def render(reference, out):
    source = cv2.imread(str(reference))
    if source is None:
        raise ValueError(f"Cannot read {reference}")
    height, width = source.shape[:2]
    source = cv2.resize(source, (320, round(320 * height / width)), interpolation=cv2.INTER_AREA)
    texture = cv2.getRectSubPix(source, (96, 96), (134, 134))
    diameter = 40
    texture = cv2.resize(texture, (diameter, diameter), interpolation=cv2.INTER_AREA)
    alpha = np.zeros((diameter, diameter), dtype=np.uint8)
    cv2.circle(alpha, (20, 20), 19, 255, -1, cv2.LINE_AA)
    alpha = alpha[:, :, None].astype(np.float32) / 255
    motion_kernel = np.ones((1, 9), dtype=np.float32) / 9

    out.mkdir(parents=True, exist_ok=False)
    video = cv2.VideoWriter(str(out / "continuous.avi"), cv2.VideoWriter_fourcc(*"MJPG"),
                            FPS, (WIDTH, HEIGHT))
    try:
        if not video.isOpened():
            raise OSError("Cannot open the MJPG video writer")
        with (out / "truth.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(("tick", "condition", "present", "u_px", "v_px", "diameter_px"))
            tick = 0
            for label, count in SEGMENTS:
                for offset in range(count):
                    present = label not in ("empty", "hidden", "distractor")
                    frame = np.full((HEIGHT, WIDTH, 3), (62, 55, 46), dtype=np.uint8)
                    cv2.line(frame, (0, 150), (WIDTH - 1, 142), (115, 108, 96), 2)
                    if label == "distractor":
                        cv2.circle(frame, (155, 92), 19, (65, 205, 165), -1, cv2.LINE_AA)
                    if present:
                        u = 55 + round(205 * offset / (count - 1))
                        if label in ("return", "blur"):
                            u = WIDTH - 1 - u
                        v = 92 + round(15 * np.sin(offset / 8))
                        roi = frame[v - 20:v + 20, u - 20:u + 20]
                        roi[:] = np.rint(texture * alpha + roi * (1 - alpha)).astype(np.uint8)
                        if label == "dim":
                            frame = np.rint(frame * 0.55).astype(np.uint8)
                        if label == "blur":
                            frame = cv2.filter2D(frame, -1, motion_kernel)
                    writer.writerow((tick, label, 1, u, v, diameter) if present
                                    else (tick, label, 0, "", "", ""))
                    video.write(frame)
                    tick += 1
    finally:
        video.release()
    print(f"Rendered {tick} labeled frames in {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True,
                        help="Use the labeled tennis-ball-ground.jpg screening reference")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    render(args.reference, args.out)
