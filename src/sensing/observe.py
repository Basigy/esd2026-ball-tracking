"""Run a read-only ball observation on a clip, camera, or synthetic frames."""

import argparse
from contextlib import contextmanager
import csv
from dataclasses import asdict
import json
from pathlib import Path
import platform
from time import monotonic

try:
    import cv2
    import numpy as np
except ImportError as exc:
    raise SystemExit("OpenCV and NumPy are required. See docs/vision-quickstart.md.") from exc

from .ball import Ball, HsvBallDetector, HsvConfig


CAPTURE_SIZE = (320, 240)
CSI_CAPTURE_SIZE = (1280, 720)   # full sensor FOV; detection still gets 320x180 (resize_for_detection)
DEFAULT_FRAMES = 120
LOG_FIELDS = (
    "tick", "read_elapsed_s", "width_px", "height_px",
    "detected", "u_px", "v_px", "radius_px", "circularity", "proc_ms",
)


def demo_frames():
    """Move a green disk, hide it for 20 frames, and show it again."""
    for tick in range(DEFAULT_FRAMES):
        frame = np.full((240, 320, 3), (38, 36, 32), dtype=np.uint8)
        cv2.rectangle(frame, (20, 190), (140, 205), (55, 210, 158), -1)
        if not 40 <= tick < 60:
            center = (36 + 2 * tick, 100 + round(25 * np.sin(tick / 12)))
            cv2.circle(frame, center, 16, (55, 210, 158), -1, cv2.LINE_AA)
        yield frame


def opencv_frames(capture, live):
    while True:
        ok, frame = capture.read()
        if not ok or frame is None:
            if live:
                raise RuntimeError("USB camera stopped delivering frames")
            return
        yield frame


def csi_frames(camera):
    while True:
        yield camera.capture_array("main")


def widest_sensor_setting(sensor_modes, prefer_detail=False):
    """Keep the widest crop; choose fast video or detailed still readout."""
    candidates = []
    for mode in sensor_modes:
        crop = mode.get("crop_limits")
        size = mode.get("size")
        depth = mode.get("bit_depth")
        if not crop or not size or depth is None:
            continue
        crop_area = crop[2] * crop[3]
        output_area = size[0] * size[1]
        if crop_area > 0 and output_area > 0:
            candidates.append((crop_area, output_area if prefer_detail else -output_area, mode))
    if not candidates:
        raise RuntimeError("CSI camera did not report usable sensor crop limits")
    best = max(candidates, key=lambda item: item[:2])[2]
    return {"output_size": tuple(best["size"]), "bit_depth": best["bit_depth"]}


def lock_exposure(camera, settle_s=1.0, sleep=None):
    """Let auto exposure / white balance settle, then freeze them.

    Laser OFF/ON frame differencing assumes only the laser changes between the
    two frames. On 2026-12-15 02:09 auto exposure/white balance shifted between
    them and white cables showed a red rise, so the real spot was ambiguous.
    Returns the applied controls (also printed for the run log).
    """
    import time

    (sleep or time.sleep)(settle_s)
    meta = camera.capture_metadata()
    controls = {"AeEnable": False, "AwbEnable": False}
    for key in ("ExposureTime", "AnalogueGain", "ColourGains"):
        if key in meta:
            controls[key] = meta[key]
    camera.set_controls(controls)
    print(f"CSI exposure locked: {controls}", flush=True)
    return controls


@contextmanager
def open_source(args):
    if args.demo:
        yield "synthetic", demo_frames()
        return

    if args.csi:
        try:
            from picamera2 import Picamera2
        except ImportError as exc:
            raise RuntimeError("CSI input requires system Picamera2 on Raspberry Pi OS") from exc
        if not Picamera2.global_camera_info():
            raise RuntimeError("No CSI camera was detected. Run rpicam-hello --list-cameras.")
        camera = Picamera2()
        try:
            sensor = widest_sensor_setting(camera.sensor_modes)
            # libcamera RGB888 appears as BGR bytes in the Python array.
            config = camera.create_video_configuration(
                main={"size": CSI_CAPTURE_SIZE, "format": "RGB888"},
                sensor=sensor, queue=False,
            )
            camera.configure(config)
            print(f"CSI sensor setting: {camera.camera_configuration()['sensor']}", flush=True)
            camera.start()
            lock_exposure(camera)
            yield "csi", csi_frames(camera)
        finally:
            camera.close()
        return

    live = args.usb is not None
    input_name = args.usb if live else str(args.video)
    capture = cv2.VideoCapture(input_name)
    try:
        if not capture.isOpened():
            raise RuntimeError(f"Cannot open input: {input_name}")
        if live:
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, CAPTURE_SIZE[0])
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, CAPTURE_SIZE[1])
        label = f"usb:{args.usb}" if live else f"video:{args.video.name}"
        yield label, opencv_frames(capture, live)
    finally:
        capture.release()


def resize_for_detection(frame, max_width=CAPTURE_SIZE[0]):
    height, width = frame.shape[:2]
    if width <= max_width:
        return frame
    scaled_height = max(1, round(height * max_width / width))
    return cv2.resize(frame, (max_width, scaled_height), interpolation=cv2.INTER_AREA)


def save_preview(path: Path, frame: np.ndarray, ball: Ball | None, tick: int, synthetic: bool):
    image = frame.copy()
    label = "NO DETECTION"
    if ball is not None:
        center = (round(ball.u_px), round(ball.v_px))
        cv2.circle(image, center, round(ball.radius_px), (255, 216, 90), 2, cv2.LINE_AA)
        cv2.circle(image, center, 3, (255, 255, 255), -1)
        label = f"BALL CANDIDATE ({center[0]}, {center[1]})"
    if synthetic:
        label = "DEMO | " + label
    cv2.putText(image, label, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(image, f"frame {tick}", (8, image.shape[0] - 8),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    if not cv2.imwrite(str(path), image):
        raise OSError(f"Cannot write preview: {path}")


def observe(args, config):
    detector = HsvBallDetector(config)
    limit = args.frames
    if limit is None and args.video is None:
        limit = DEFAULT_FRAMES
    with open_source(args) as (source, frames):
        args.out.mkdir(parents=True, exist_ok=False)
        frame_count = 0
        detected_count = 0
        proc_ms_sum = 0.0
        start = monotonic()
        with (args.out / "observations.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=LOG_FIELDS)
            writer.writeheader()
            for tick, frame in enumerate(frames):
                read_elapsed_s = monotonic() - start
                t0 = monotonic()
                image = resize_for_detection(frame)
                ball = detector.detect(image)
                proc_ms = (monotonic() - t0) * 1000
                height, width = image.shape[:2]
                writer.writerow({
                    "tick": tick,
                    "read_elapsed_s": f"{read_elapsed_s:.6f}",
                    "width_px": width,
                    "height_px": height,
                    "detected": int(ball is not None),
                    "proc_ms": f"{proc_ms:.6f}",
                    **(asdict(ball) if ball is not None else {}),
                })
                if ball is not None and detected_count == 0:
                    save_preview(args.out / "detected.png", image, ball, tick, args.demo)
                if ball is None and frame_count - detected_count == 0:
                    save_preview(args.out / "not-detected.png", image, ball, tick, args.demo)
                frame_count += 1
                detected_count += int(ball is not None)
                proc_ms_sum += proc_ms
                if frame_count == limit:
                    break
    if frame_count == 0:
        raise RuntimeError("No frames were decoded. Check the input and codec.")
    summary = {
        "source": source,
        "frames": frame_count,
        "detected_frames": detected_count,
        "no_detection_frames": frame_count - detected_count,
        "mean_proc_ms": proc_ms_sum / frame_count,
        "processing_max_width_px": CAPTURE_SIZE[0],
        "settings": asdict(config),
        "python": platform.python_version(),
        "opencv": cv2.__version__,
        "numpy": np.__version__,
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"{source}: {detected_count}/{frame_count} frames with a candidate. Results: {args.out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Use built-in synthetic frames")
    source.add_argument("--video", type=Path, help="Read a local video file")
    source.add_argument("--usb", type=int, metavar="INDEX", help="Open a USB camera")
    source.add_argument("--csi", action="store_true", help="Open a Pi CSI camera via Picamera2")
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    parser.add_argument("--frames", type=int, help="Limit the number of frames")
    parser.add_argument("--hsv-lower", type=int, nargs=3, default=HsvConfig.lower)
    parser.add_argument("--hsv-upper", type=int, nargs=3, default=HsvConfig.upper)
    args = parser.parse_args()
    if args.frames is not None and args.frames < 1:
        parser.error("--frames must be positive")
    if args.usb is not None and args.usb < 0:
        parser.error("--usb must be nonnegative")
    if args.video is not None and not args.video.is_file():
        parser.error("--video must be a readable local file")
    try:
        config = HsvConfig(tuple(args.hsv_lower), tuple(args.hsv_upper))
        observe(args, config)
    except (OSError, RuntimeError, ValueError, cv2.error) as exc:
        parser.exit(1, f"Observation failed: {exc}\n")


if __name__ == "__main__":
    main()
