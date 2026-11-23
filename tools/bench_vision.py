"""Score tennis ball detectors on labeled photos and controlled image changes."""

import argparse
from collections import defaultdict
import csv
from dataclasses import dataclass
from hashlib import file_digest
import json
from math import hypot
import os
from pathlib import Path
import platform
import random
from time import perf_counter
from typing import Callable

import cv2
import numpy as np

from src.sensing.ball import HsvBallDetector, HsvConfig


Point = tuple[float, float]
Label = tuple[float, float, float]
Detector = Callable[[np.ndarray], Point | None]
REFERENCE_WIDTH = 320
CONFIDENCE = 0.25


@dataclass(frozen=True)
class Sample:
    name: str
    split: str
    condition: str
    image: np.ndarray
    truth: Label | None


def at_width(image, width):
    height, current_width = image.shape[:2]
    return cv2.resize(image, (width, round(height * width / current_width)), interpolation=cv2.INTER_AREA)


def variations(image, truth):
    yield "original", image, truth
    yield "dim", np.rint(image * 0.55).astype(np.uint8), truth
    kernel = np.ones((1, 15), dtype=np.float32) / 15
    yield "blur", cv2.filter2D(image, -1, kernel), truth
    height, width = image.shape[:2]
    small_width, small_height = round(width * 0.40), round(height * 0.40)
    small = cv2.resize(image, (small_width, small_height), interpolation=cv2.INTER_AREA)
    top, left = (height - small_height) // 2, (width - small_width) // 2
    canvas = cv2.copyMakeBorder(small, top, height - small_height - top,
                                left, width - small_width - left, cv2.BORDER_REPLICATE)
    if truth is not None:
        u, v, diameter = truth
        truth = (u * small_width / width + left / 2,
                 v * small_height / height + top / 2, diameter * small_width / width)
    yield "small", canvas, truth


def read_sample(path, frame_number):
    if frame_number is None:
        return cv2.imread(str(path))
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened() or not capture.set(cv2.CAP_PROP_POS_FRAMES, frame_number):
            return None
        ok, frame = capture.read()
        return frame if ok else None
    finally:
        capture.release()


def load_samples(manifest, inputs, original_only):
    records = json.loads(manifest.read_text(encoding="utf-8"))
    samples, files = [], {}
    for row in records:
        path = inputs / row["file"]
        frame_number = row.get("frame")
        image = read_sample(path, frame_number)
        if image is None:
            raise ValueError(f"Cannot read fixture {path}")
        if at_width(image, REFERENCE_WIDTH).shape[0] != row["height_320"]:
            raise ValueError(f"Fixture dimensions do not match the label: {path}")
        if row["file"] not in files:
            with path.open("rb") as stream:
                files[row["file"]] = file_digest(stream, "sha256").hexdigest()
        base = at_width(image, 2 * REFERENCE_WIDTH)
        label = tuple(row["ball"]) if row["ball"] is not None else None
        name = path.stem if frame_number is None else f"{path.stem}:{frame_number}"
        for condition, frame, truth in variations(base, label):
            samples.append(Sample(name, row["split"], condition, frame, truth))
            if original_only:
                break
    if not samples:
        raise ValueError("Manifest has no images or frames")
    return samples, files


def hsv_detector(config):
    detector = HsvBallDetector(config)

    def detect(image):
        candidate = detector.detect(image)
        if candidate is not None:
            return candidate.u_px, candidate.v_px
        return None

    return detect


def yolo_detector(weights, width, confidence):
    from ultralytics import YOLO, settings

    settings.update({"sync": False})
    model = YOLO(str(weights), task="detect")
    class_id = next(index for index, name in model.names.items() if name == "sports ball")

    def detect(image):
        boxes = model.predict(image, device="cpu", rect=False, imgsz=width,
                              conf=confidence, classes=[class_id], verbose=False)[0].boxes
        if not len(boxes):
            return None
        x1, y1, x2, y2 = boxes.xyxy[int(boxes.conf.argmax())].tolist()
        return (x1 + x2) / 2, (y1 + y2) / 2

    return detect


def ssd_detector(weights, confidence):
    import torch
    from torchvision.models.detection import (
        SSDLite320_MobileNet_V3_Large_Weights,
        ssdlite320_mobilenet_v3_large,
    )

    model = ssdlite320_mobilenet_v3_large(weights=None, weights_backbone=None,
                                         num_classes=91).eval()
    model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
    class_id = SSDLite320_MobileNet_V3_Large_Weights.DEFAULT.meta["categories"].index("sports ball")

    def detect(image):
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        frame = torch.from_numpy(rgb).permute(2, 0, 1).float().div_(255)
        with torch.inference_mode():
            boxes = model([frame])[0]
        allowed = (boxes["labels"] == class_id) & (boxes["scores"] >= confidence)
        indices = torch.where(allowed)[0]
        if not len(indices):
            return None
        best = indices[boxes["scores"][indices].argmax()]
        x1, y1, x2, y2 = boxes["boxes"][best].tolist()
        return (x1 + x2) / 2, (y1 + y2) / 2

    return detect


def score(truth, point):
    if truth is None:
        return ("false_positive" if point is not None else "true_negative"), None
    if point is None:
        return "miss", None
    u, v, diameter = truth
    error = hypot(point[0] - u, point[1] - v)
    return ("hit" if error <= max(4, 0.25 * diameter) else "wrong_location"), error


def run(args):
    os.environ.setdefault("YOLO_CONFIG_DIR", str(Path(".local/ultralytics").resolve()))
    os.environ.setdefault("MPLCONFIGDIR", str(Path(".local/matplotlib").resolve()))
    import torch
    import torchvision
    import ultralytics

    cv2.setNumThreads(1)
    torch.set_num_threads(1)
    samples, image_hashes = load_samples(args.manifest, args.inputs, args.original_only)
    names = ("yolo26n.pt", "yolo11n.pt", "ssdlite320_mobilenet_v3_large_coco-a79551df.pth")
    models = {name: args.models / name for name in names}
    hashes = {}
    for name, path in models.items():
        with path.open("rb") as stream:
            hashes[name] = file_digest(stream, "sha256").hexdigest()
    hsv_configs = {
        "HSV-original": HsvConfig(),
        "HSV-size": HsvConfig(max_area_fraction=0.82),
        "HSV-wide": HsvConfig(lower=(17, 60, 45), upper=(55, 255, 255),
                              min_area_fraction=0.0004, max_area_fraction=0.82, min_circularity=0.66),
    }
    detectors = {name: (320, hsv_detector(config)) for name, config in hsv_configs.items()}
    detectors.update({
        "YOLO26n-320": (320, yolo_detector(models[names[0]], 320, args.confidence)),
        "YOLO11n-320": (320, yolo_detector(models[names[1]], 320, args.confidence)),
        "YOLO26n-640": (640, yolo_detector(models[names[0]], 640, args.confidence)),
        "SSDLite-320": (320, ssd_detector(models[names[2]], args.confidence)),
    })
    if args.ncnn_dir is not None:
        for path in sorted(args.ncnn_dir.glob("*.ncnn.*")):
            with path.open("rb") as stream:
                hashes[path.name] = file_digest(stream, "sha256").hexdigest()
        detectors["YOLO26n-NCNN-320"] = (320, yolo_detector(args.ncnn_dir, 320, args.confidence))
    for width, detector in detectors.values():
        detector(at_width(samples[0].image, width))
    args.out.mkdir(parents=True, exist_ok=False)
    first_outcomes = {}
    times = defaultdict(list)
    fields = (
        "rep", "detector", "sample", "split", "condition", "image_width",
        "truth_u320", "truth_v320", "truth_diameter320", "u320", "v320", "error320", "result", "ms",
    )
    with (args.out / "screening.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for rep in range(args.repeats):
            order = [(name, sample) for name in detectors for sample in samples]
            random.Random(20261123 + rep).shuffle(order)
            for name, sample in order:
                width, detect = detectors[name]
                start = perf_counter()
                point = detect(at_width(sample.image, width))
                elapsed = (perf_counter() - start) * 1000
                if point is not None:
                    point = tuple(coordinate * REFERENCE_WIDTH / width for coordinate in point)
                result, error = score(sample.truth, point)
                key = (name, sample.name, sample.condition)
                if first_outcomes.setdefault(key, result) != result:
                    raise RuntimeError(f"Inconsistent repeated outcome for {key}")
                times[name].append(elapsed)
                u, v, diameter = sample.truth if sample.truth is not None else (None, None, None)
                predicted_u, predicted_v = point if point is not None else (None, None)
                writer.writerow(dict(rep=rep, detector=name, sample=sample.name, split=sample.split,
                                     condition=sample.condition, image_width=width, truth_u320=u,
                                     truth_v320=v, truth_diameter320=diameter, u320=predicted_u,
                                     v320=predicted_v, error320=error, result=result, ms=elapsed))
    summary = {
        "image_hashes": image_hashes,
        "weights_hashes": hashes,
        "repeats": args.repeats,
        "cases_per_repeat": len(samples),
        "confidence": args.confidence,
        "cpu_threads_requested": 1,
        "platform": platform.platform(),
        "versions": dict(python=platform.python_version(), opencv=cv2.__version__, torch=torch.__version__,
                         torchvision=torchvision.__version__, ultralytics=ultralytics.__version__),
        "median_p95_ms": {name: np.percentile(values, [50, 95]).tolist() for name, values in times.items()},
    }
    (args.out / "environment.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"{len(samples)} cases × {len(detectors)} detectors × {args.repeats} runs: {args.out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("tests/fixtures/tennis-screening.json"))
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--models", type=Path, default=Path(".local/models"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--confidence", type=float, default=CONFIDENCE)
    parser.add_argument("--original-only", action="store_true", help="Skip controlled image variations")
    parser.add_argument("--ncnn-dir", type=Path, help="Optional exported YOLO26n NCNN folder")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    if not 0 < args.confidence <= 1:
        parser.error("--confidence must be in (0, 1]")
    if args.ncnn_dir is not None and not args.ncnn_dir.is_dir():
        parser.error("--ncnn-dir must be an existing directory")
    try:
        run(args)
    except (ValueError, OSError, RuntimeError, cv2.error) as exc:
        parser.exit(1, f"Screening failed: {exc}\n")


if __name__ == "__main__":
    main()
