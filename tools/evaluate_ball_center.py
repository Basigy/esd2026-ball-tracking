"""Compare YOLO box centers with manual tennis-ball centers on one video.

This measures only the visual target coordinate. No real laser spot or servo
movement is involved. Run with the native NCNN environment on the host.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from math import hypot
from pathlib import Path
from statistics import fmean, median

import cv2

from src.sensing.native_ncnn import NcnnBallDetector
from src.sensing.ball_center import estimate_ball_center


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def annotations(path: Path) -> dict[int, dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    result = {}
    for row in rows:
        frame = int(row["frame"])
        if frame in result:
            raise ValueError(f"Duplicate frame {frame}")
        result[frame] = row
    if not result:
        raise ValueError("No annotated frames")
    return result


def evaluate(video: Path, labels: Path, weights: Path, threads: int) -> dict:
    by_frame = annotations(labels)
    detector = NcnnBallDetector(weights, 320, 0.25, threads)
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError(f"Cannot decode {video}")
    seen = set()
    details = []
    frame_index = 0
    decoded_size = None
    try:
        while True:
            okay, image = cap.read()
            if not okay:
                break
            if frame_index in by_frame:
                row = by_frame[frame_index]
                seen.add(frame_index)
                height, width = image.shape[:2]
                decoded_size = [width, height]
                box = detector(image)
                fields = [row[key].strip() for key in ("cx", "cy", "width", "height")]
                if any(fields) and not all(fields):
                    raise ValueError(f"Incomplete annotation at frame {frame_index}")
                annotated = all(fields)
                record = {"frame": frame_index, "condition": row["condition"], "annotated_ball": annotated,
                          "detected": box is not None}
                if annotated:
                    target_u = float(row["cx"]) * width
                    target_v = float(row["cy"]) * height
                    radius = min(float(row["width"]) * width, float(row["height"]) * height) / 2
                    if radius <= 0:
                        raise ValueError(f"Invalid radius at frame {frame_index}")
                    if box is not None:
                        center_u, center_v = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                        error = hypot(center_u - target_u, center_v - target_v)
                        refined = estimate_ball_center(image, box)
                        refined_error = hypot(refined.point.u - target_u, refined.point.v - target_v)
                        record.update(error_px=error, error_as_ball_radius=error / radius,
                                      refined_error_px=refined_error,
                                      refined_error_as_ball_radius=refined_error / radius,
                                      refinement_method=refined.method, confidence=box[4])
                details.append(record)
            frame_index += 1
    finally:
        cap.release()
    if seen != by_frame.keys():
        raise ValueError(f"Video ended before annotated frames: {sorted(by_frame.keys() - seen)}")
    positive = [row for row in details if row["annotated_ball"]]
    errors = [row["error_px"] for row in positive if row["detected"]]
    normalized = [row["error_as_ball_radius"] for row in positive if row["detected"]]
    refined_errors = [row["refined_error_px"] for row in positive if row["detected"]]
    refined_normalized = [row["refined_error_as_ball_radius"] for row in positive if row["detected"]]
    negative = [row for row in details if not row["annotated_ball"]]
    return {
        "video": video.name, "video_sha256": sha256(video), "labels": labels.name,
        "weights": str(weights), "model_param_sha256": sha256(weights / "model.ncnn.param"),
        "model_bin_sha256": sha256(weights / "model.ncnn.bin"),
        "native_ncnn": detector.version, "threads": threads, "input_size": 320,
        "confidence_threshold": 0.25, "decoded_frames": frame_index,
        "decoded_frame_size_px": decoded_size,
        "annotated_positive": len(positive), "positive_detected": len(errors),
        "annotated_negative": len(negative),
        "negative_false_positive": sum(row["detected"] for row in negative),
        "mean_center_error_px_on_detected": fmean(errors) if errors else None,
        "median_center_error_px_on_detected": median(errors) if errors else None,
        "max_center_error_px_on_detected": max(errors) if errors else None,
        "center_within_quarter_ball_radius": sum(value <= 0.25 for value in normalized),
        "center_within_half_ball_radius": sum(value <= 0.5 for value in normalized),
        "refinement_used": sum(row.get("refinement_method") == "yellow_green_contour" for row in positive),
        "refined_mean_center_error_px_on_detected": fmean(refined_errors) if refined_errors else None,
        "refined_max_center_error_px_on_detected": max(refined_errors) if refined_errors else None,
        "refined_center_within_quarter_ball_radius": sum(value <= 0.25 for value in refined_normalized),
        "refined_center_within_half_ball_radius": sum(value <= 0.5 for value in refined_normalized),
        "refinement_improved_over_1px": sum(row["error_px"] - row["refined_error_px"] > 1 for row in positive if row["detected"]),
        "refinement_worsened_over_1px": sum(row["refined_error_px"] - row["error_px"] > 1 for row in positive if row["detected"]),
        "per_frame": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--weights", type=Path, default=Path(".local/models/yolo26n_ncnn_model"))
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.video, args.labels, args.weights, args.threads)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "per_frame"}, indent=2))


if __name__ == "__main__":
    main()
