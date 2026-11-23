"""Illustrate fixed-camera framing with known static marker positions."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


SCENE_HEIGHT = 260
VIEW_HEIGHT = 180
RADIUS = 16
MARKERS = (194, 178, 150, 125, 100, 82, 68, 58)
TOPS = {"low": 80, "raised": 40}


def coverage(top):
    return [top <= y - RADIUS and y + RADIUS < top + VIEW_HEIGHT for y in MARKERS]


def draw(out):
    summary = {
        "scene_height": SCENE_HEIGHT, "frame_height": VIEW_HEIGHT, "marker_radius": RADIUS,
        "marker_y": MARKERS,
        "views": {name: {"top": top, "complete_markers": sum(coverage(top)), "inside": coverage(top)}
                  for name, top in TOPS.items()},
    }
    canvas = np.full((640, 1000, 3), (248, 246, 241), dtype=np.uint8)
    ink = (66, 49, 29)

    def title(text, x, y, size=0.67, thickness=1):
        cv2.putText(canvas, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX,
                    size, ink, thickness, cv2.LINE_AA)

    title("Fixed camera framing test", 42, 61, 1.1, 2)
    title("Same-size image window, shifted upward.", 43, 100)
    scale, chart_top = 1.64, 162
    for (name, top), x in zip(TOPS.items(), (143, 625)):
        y1, y2 = round(chart_top + top * scale), round(chart_top + (top + VIEW_HEIGHT) * scale)
        cv2.rectangle(canvas, (x - 50, chart_top), (x + 175, round(chart_top + SCENE_HEIGHT * scale)),
                      (230, 226, 217), -1)
        cv2.rectangle(canvas, (x - 48, y1), (x + 173, y2), (244, 222, 190), -1)
        cv2.rectangle(canvas, (x - 48, y1), (x + 173, y2), (175, 112, 46), 2)
        title(f"{name.upper()} VIEW: {sum(coverage(top))}/8 complete", x - 60, 140, 0.64, 2)
        for i, (pos, visible) in enumerate(zip(MARKERS, coverage(top)), 1):
            cx = x + ((i - 1) % 3) * 53
            cy = round(chart_top + scale * pos)
            outer = (108, 133, 43) if visible else (104, 103, 194)
            cv2.circle(canvas, (cx, cy), round(RADIUS * scale), outer, 2, cv2.LINE_AA)
            title(str(i), cx - 7, cy + 6, 0.55)
    title("Blue box: camera view    Green: fully visible    Red: clipped or outside", 44, 620, 0.59)
    out.mkdir(parents=True, exist_ok=False)
    if not cv2.imwrite(str(out / "framing.png"), canvas):
        raise OSError("Cannot write framing diagram")
    (out / "framing.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    for name, result in summary["views"].items():
        print(f"{name}: {result['complete_markers']}/{len(MARKERS)} fully visible")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    draw(parser.parse_args().out)
