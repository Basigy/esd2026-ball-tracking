"""Compare HSV and YOLO on the same local photo or video."""

import argparse
from contextlib import contextmanager
import csv
from dataclasses import asdict
from functools import partial
import json
import os
from pathlib import Path
import platform
import struct
from time import perf_counter

from .ball import HsvBallDetector, HsvConfig
from .observe import CAPTURE_SIZE, cv2, opencv_frames, resize_for_detection
from .run_profile import hash_file, model_hashes, resolve_settings


@contextmanager
def file_frames(args):
    if args.image:
        frame = cv2.imread(str(args.image))
        if frame is None:
            raise ValueError("Cannot decode the image")
        yield iter((frame,))
        return
    capture = cv2.VideoCapture(str(args.video))
    try:
        if not capture.isOpened():
            raise ValueError("Cannot open the video")
        yield opencv_frames(capture, live=False)
    finally:
        capture.release()


def write_preview(path, image, hsv_ball, yolo_box):
    preview = image.copy()
    if hsv_ball is not None:
        center = (round(hsv_ball.u_px), round(hsv_ball.v_px))
        cv2.circle(preview, center, round(hsv_ball.radius_px), (40, 220, 255), 2)
    if yolo_box is not None:
        x1, y1, x2, y2 = (round(value) for value in yolo_box[:4])
        cv2.rectangle(preview, (x1, y1), (x2, y2), (255, 198, 50), 2)
    header = f"HSV {'yes' if hsv_ball else 'no'}  |  YOLO "
    header += f"{yolo_box[4]:.2f}" if yolo_box is not None else "no"
    preview[:24] = (28, 26, 22)
    cv2.putText(preview, header, (8, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.47,
                (255, 255, 255), 1, cv2.LINE_AA)
    if not cv2.imwrite(str(path), preview):
        raise OSError(f"Cannot write preview: {path}")


def load_predictor(args):
    if args.native_ncnn:
        from .native_ncnn import NcnnBallDetector

        detector = NcnnBallDetector(args.weights, args.imgsz, args.confidence, args.threads)

        def predict(frame):
            return detector(frame), None

        return predict, {"backend": "native-ncnn", "ncnn": detector.version, "threads": args.threads}

    os.environ.setdefault("YOLO_CONFIG_DIR", str(Path(".local/ultralytics").resolve()))
    os.environ.setdefault("MPLCONFIGDIR", str(Path(".local/matplotlib").resolve()))
    try:
        import torch
        import ultralytics
    except ImportError as exc:
        raise RuntimeError("Install requirements-yolo.txt in the optional YOLO environment") from exc
    ultralytics.settings.update({"sync": False})
    if args.weights.is_dir():
        from ultralytics.utils import YAML

        metadata = YAML.load(args.weights / "metadata.yaml")
        if list(metadata.get("imgsz", [])) != [args.imgsz, args.imgsz]:
            raise ValueError("NCNN image size is fixed at export. Match --imgsz to the export.")
    model = ultralytics.YOLO(str(args.weights), task="detect")
    matching = [index for index, name in model.names.items() if name == "sports ball"]
    if len(matching) != 1:
        raise ValueError("The model must have a single 'sports ball' class")
    predict_opts = dict(device="cpu", imgsz=args.imgsz, rect=False,
                        conf=args.confidence, classes=matching, verbose=False)
    return partial(ultralytics_prediction, model, predict_opts), {
        "backend": "ultralytics", "ultralytics": ultralytics.__version__, "torch": torch.__version__,
    }


def ultralytics_prediction(model, options, image):
    boxes = model.predict(image, **options)[0].boxes
    if not len(boxes):
        return None, 0
    chosen = int(boxes.conf.argmax().item())
    return [*boxes.xyxy[chosen].tolist(), float(boxes.conf[chosen].item())], len(boxes)


def peak_rss_mib():
    try:
        import resource
    except ImportError:
        return None
    if platform.system() not in ("Darwin", "Linux"):
        return None
    max_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return max_rss / (1024 ** (2 if platform.system() == "Darwin" else 1))


def describe_run(args, hashes):
    media = args.image or args.video
    input_label = media.name if media else "csi" if args.csi else f"usb:{args.usb}"
    return {
        "input": input_label,
        "weights": args.weights.name,
        "weights_sha256": hashes.get(args.weights.name),
        "model_files_sha256": hashes,
        "profile": args.profile.name if args.profile else None,
        "profile_sha256": hash_file(args.profile) if args.profile else None,
        "device": "cpu",
        "imgsz": args.imgsz,
        "confidence": args.confidence,
        "frame_limit": args.frames,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "python_bits": struct.calcsize("P") * 8,
        "opencv": cv2.__version__,
    }


def preflight(args, details):
    with file_frames(args) as frames:
        frame = next(frames, None)
        if frame is None:
            raise ValueError("No frames were decoded. Check the input and codec.")
        image = resize_for_detection(frame, max(CAPTURE_SIZE[0], args.imgsz))
    predict, runtime = load_predictor(args)
    candidate, _ = predict(image)
    report = {
        **details, **runtime, "status": "ready", "first_frame_size": list(image.shape[1::-1]),
        "first_frame_detected": candidate is not None,
    }
    print(json.dumps(report, indent=2))


def compare(args, details):
    predict, runtime = load_predictor(args)
    config = HsvConfig()
    detector = HsvBallDetector(config)
    fields = (
        "tick", "width_px", "height_px", "hsv_detected", "hsv_u_px", "hsv_v_px", "hsv_ms",
        "yolo_detected", "yolo_candidates", "yolo_u_px", "yolo_v_px", "yolo_conf", "yolo_ms",
    )
    counts = dict(frames=0, hsv_detected_frames=0, yolo_detected_frames=0, disagreements=0)
    hsv_ms_sum = yolo_ms_sum = 0.0
    input_width = max(CAPTURE_SIZE[0], args.imgsz)
    args.out.mkdir(parents=True, exist_ok=False)
    with file_frames(args) as frames, (args.out / "comparison.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for tick, frame in enumerate(frames):
            image = resize_for_detection(frame, input_width)
            height, width = image.shape[:2]
            if tick == 0:
                detector.detect(image)
                predict(image)
            start = perf_counter()
            hsv_ball = detector.detect(image)
            hsv_ms = (perf_counter() - start) * 1000
            start = perf_counter()
            best_box, candidate_count = predict(image)
            yolo_ms = (perf_counter() - start) * 1000
            row = {
                "tick": tick,
                "width_px": width,
                "height_px": height,
                "hsv_detected": int(hsv_ball is not None),
                "hsv_ms": f"{hsv_ms:.6f}",
                "yolo_detected": int(best_box is not None),
                "yolo_candidates": candidate_count,
                "yolo_ms": f"{yolo_ms:.6f}",
            }
            if hsv_ball is not None:
                row.update(hsv_u_px=hsv_ball.u_px, hsv_v_px=hsv_ball.v_px)
            if best_box is not None:
                x1, y1, x2, y2, confidence = best_box
                row.update(yolo_u_px=(x1 + x2) / 2, yolo_v_px=(y1 + y2) / 2, yolo_conf=confidence)
            writer.writerow(row)
            counts["frames"] += 1
            counts["hsv_detected_frames"] += row["hsv_detected"]
            counts["yolo_detected_frames"] += row["yolo_detected"]
            if row["hsv_detected"] != row["yolo_detected"]:
                counts["disagreements"] += 1
            hsv_ms_sum += hsv_ms
            yolo_ms_sum += yolo_ms
            if tick == 0:
                write_preview(args.out / "preview.png", image, hsv_ball, best_box)
            if counts["frames"] == args.frames:
                break
    count = counts["frames"]
    if count == 0:
        raise ValueError("No frames were decoded")
    summary = {
        **details, **counts, **runtime,
        "status": "complete",
        "input_sha256": hash_file(args.image or args.video),
        "hsv_settings": asdict(config),
        "mean_hsv_ms": hsv_ms_sum / count,
        "mean_yolo_ms": yolo_ms_sum / count,
        "peak_rss_mib": peak_rss_mib(),
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Compared {count} frame(s). Results: {args.out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--image", type=Path)
    inputs.add_argument("--video", type=Path)
    parser.add_argument("--weights", type=Path,
                        help="Trusted local COCO .pt weights or an NCNN export directory")
    parser.add_argument("--profile", type=Path, help="Versioned configuration and model checksums")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--preflight", action="store_true", help="Verify settings, model and one input frame")
    parser.add_argument("--frames", type=int, help="Maximum frame count")
    parser.add_argument("--imgsz", type=int)
    parser.add_argument("--confidence", type=float)
    parser.add_argument("--native-ncnn", action=argparse.BooleanOptionalAction, help="Use NCNN without PyTorch")
    parser.add_argument("--threads", type=int, help="CPU threads for native NCNN")
    args = parser.parse_args()
    try:
        expected_hashes = resolve_settings(args)
    except (OSError, ValueError) as exc:
        parser.error(f"Cannot load profile: {exc}")
    if not (args.image or args.video).is_file():
        parser.error("Input must be a local file")
    if args.weights is None:
        parser.error("Specify --weights or --profile")
    if args.preflight == (args.out is not None):
        parser.error("Choose --preflight or an --out directory for the full run")
    if args.frames is not None and args.frames < 1:
        parser.error("--frames must be positive")
    if args.native_ncnn and (not args.weights.is_dir() or args.threads < 1):
        parser.error("Native NCNN requires an export directory and a positive thread count")
    if not 0 < args.confidence <= 1 or args.imgsz < 32 or args.imgsz % 32:
        parser.error("Use confidence in (0, 1] and imgsz as a positive multiple of 32")
    try:
        if args.out is not None and args.out.exists():
            raise ValueError("Output directory already exists. Use a new --out path.")
        hashes = model_hashes(args.weights, expected_hashes)
        details = describe_run(args, hashes)
        if args.preflight:
            preflight(args, details)
        else:
            compare(args, details)
    except (OSError, RuntimeError, ValueError, cv2.error) as exc:
        parser.exit(1, f"Comparison failed: {exc}\n")


if __name__ == "__main__":
    main()
