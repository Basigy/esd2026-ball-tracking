"""Compare the top tennis-ball box from two YOLO checkpoints on labeled images."""

import argparse
import csv
import json
from pathlib import Path
from statistics import mean

from ultralytics import YOLO, settings
from ultralytics.utils.metrics import box_iou


def evaluate(weights, class_name, images, confidence):
    model = YOLO(str(weights))
    class_id = next(index for index, name in model.names.items() if name == class_name)
    return list(model.predict(
        [str(path) for path in images], imgsz=320, rect=False, device="cpu",
        conf=confidence, classes=[class_id], max_det=1, verbose=False,
    ))


def score(result, label):
    if not len(result.boxes):
        return "miss" if label else "true_negative", None
    if not label:
        return "false_positive", None
    _, cx, cy, width, height = label
    image_height, image_width = result.orig_shape
    truth = result.boxes.xyxy.new_tensor([[
        (cx - width / 2) * image_width, (cy - height / 2) * image_height,
        (cx + width / 2) * image_width, (cy + height / 2) * image_height,
    ]])
    iou = float(box_iou(truth, result.boxes.xyxy)[0, 0])
    return ("hit" if iou >= 0.5 else "wrong_location"), iou


def compare(dataset, baseline, trained, output, confidence):
    images = sorted((dataset / "images" / "test").glob("*.jpg"))
    if not images:
        raise ValueError("No test images in dataset")
    output.mkdir(parents=True, exist_ok=False)
    labels = [
        tuple(map(float, (dataset / "labels" / "test" / f"{path.stem}.txt").read_text().split()))
        for path in images
    ]
    summary = {}
    with (output / "comparison.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("model", "frame", "outcome", "confidence", "iou"))
        for name, weights, class_name in (
            ("pretrained", baseline, "sports ball"),
            ("fine_tuned", trained, "tennis_ball"),
        ):
            rows = []
            results = evaluate(weights, class_name, images, confidence)
            for path, label, result in zip(images, labels, results, strict=True):
                outcome, iou = score(result, label)
                rows.append((outcome, iou))
                probability = float(result.boxes.conf[0]) if len(result.boxes) else None
                writer.writerow((name, path.stem, outcome, probability, iou))
            ious = [iou for _, iou in rows if iou is not None]
            summary[name] = {
                "test_images": len(images),
                "positives": sum(bool(label) for label in labels),
                "hits": sum(outcome == "hit" for outcome, _ in rows),
                "misses": sum(outcome == "miss" for outcome, _ in rows),
                "wrong_locations": sum(outcome == "wrong_location" for outcome, _ in rows),
                "false_positives_on_negatives": sum(outcome == "false_positive" for outcome, _ in rows),
                "mean_iou_when_detected": mean(ious) if ious else None,
            }
    print(json.dumps({"confidence": confidence, "imgsz": 320, "results": summary}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("trained", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--confidence", default=0.25, type=float)
    args = parser.parse_args()
    settings.update({"sync": False})
    compare(args.dataset, args.baseline, args.trained, args.output, args.confidence)
