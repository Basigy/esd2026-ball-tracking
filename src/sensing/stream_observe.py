"""Read a camera or paced video and save fresh detections for inspection."""

import argparse
from collections import deque
from contextlib import nullcontext
import csv
from dataclasses import dataclass
import json
from pathlib import Path
from threading import Condition, Event, Thread
from time import monotonic, sleep

from .compare_detectors import describe_run, load_predictor, write_preview
from .observe import cv2, np, open_source, resize_for_detection
from .preview import PreviewServer
from .run_profile import model_hashes, resolve_settings


@dataclass(frozen=True)
class Frame:
    index: int
    received_at: float
    image: np.ndarray
    display_image: np.ndarray | None = None


class FrameBuffer:
    def __init__(self, fifo=False):
        self.ready = Condition()
        self.pending = deque()
        self.fifo = fifo
        self.closed = False
        self.error = None
        self.received = self.discarded = self.peak_pending = 0

    def put(self, frame):
        with self.ready:
            if not self.fifo and self.pending:
                self.pending.popleft()
                self.discarded += 1
            self.pending.append(frame)
            self.received += 1
            self.peak_pending = max(self.peak_pending, len(self.pending))
            self.ready.notify()

    def close(self, error=None):
        with self.ready:
            self.closed = True
            self.error = error
            self.ready.notify_all()

    def get(self, timeout):
        with self.ready:
            if not self.ready.wait_for(lambda: self.closed or self.pending, timeout):
                raise RuntimeError("No new frame arrived within the input timeout")
            if self.error is not None:
                raise RuntimeError("Input stopped: " + str(self.error))
            return self.pending.popleft() if self.pending else None


def capture(args, buffer, stop, start, high_res_preview=False):
    video_writer = None
    try:
        with open_source(args) as (_, frames), (args.out / "capture.csv").open(
            "w", newline="", encoding="utf-8"
        ) as stream:
            writer = csv.writer(stream)
            writer.writerow(("frame_id", "received_elapsed_s", "width_px", "height_px"))
            deadline = monotonic()
            recording_size = None
            for index in range(args.frames):
                wait = max(0, deadline - monotonic()) if args.video else 0
                if stop.wait(wait):
                    break
                source_image = next(frames, None)
                if source_image is None:
                    break
                received_at = monotonic()
                display_image = (
                    resize_for_detection(source_image, max_width=640)
                    if high_res_preview else None
                )
                image = resize_for_detection(source_image)
                buffer.put(Frame(index, received_at, image, display_image))
                height, width = image.shape[:2]
                writer.writerow((index, received_at - start, width, height))
                if args.record:
                    record_size = (width + width % 2, height + height % 2)
                    if video_writer is None:
                        recording_size = record_size
                        video_writer = cv2.VideoWriter(
                            str(args.out / "captured.avi"), cv2.VideoWriter_fourcc(*"MJPG"),
                            args.fps, recording_size,
                        )
                        if not video_writer.isOpened():
                            raise RuntimeError("Cannot open the MJPG recording writer")
                    if record_size != recording_size:
                        raise RuntimeError("Recording frame size changed during capture")
                    recording_frame = (
                        cv2.copyMakeBorder(image, 0, height % 2, 0, width % 2, cv2.BORDER_REPLICATE)
                        if height % 2 or width % 2 else image
                    )
                    video_writer.write(recording_frame)
                if args.video:
                    deadline = max(deadline + 1 / args.fps, monotonic())
    except Exception as exc:
        buffer.close(exc)
    else:
        buffer.close()
    finally:
        if video_writer is not None:
            video_writer.release()


def box_for_display(box, detection_image, display_image):
    if box is None:
        return None
    source_h, source_w = detection_image.shape[:2]
    display_h, display_w = display_image.shape[:2]
    x1, y1, x2, y2, confidence = box
    return (x1 * display_w / source_w, y1 * display_h / source_h,
            x2 * display_w / source_w, y2 * display_h / source_h, confidence)


def run(args, hashes, preview=None):
    predict, runtime = load_predictor(args)
    # Model setup should not be counted as a delay caused by the input buffer.
    predict(np.full((180, 320, 3), 64, dtype=np.uint8))
    args.out.mkdir(parents=True, exist_ok=False)
    buffer = FrameBuffer(args.fifo_test)
    stop = Event()
    fields = (
        "frame_id", "received_elapsed_s", "age_at_start_ms", "processing_ms",
        "width_px", "height_px", "detected", "u_px", "v_px", "confidence",
    )
    ages = []
    processed = detected = 0
    start = monotonic()
    reader = Thread(target=capture, args=(args, buffer, stop, start, preview is not None), daemon=True)
    reader.start()
    try:
        with (args.out / "stream.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            while (frame := buffer.get(args.input_timeout_s)) is not None:
                t0 = monotonic()
                ages.append((t0 - frame.received_at) * 1000)
                if args.delay_ms:
                    sleep(args.delay_ms / 1000)
                box, _ = predict(frame.image)
                elapsed = (monotonic() - t0) * 1000
                if preview is not None:
                    display = frame.display_image if frame.display_image is not None else frame.image
                    preview.publish(frame.index, display,
                                    box_for_display(box, frame.image, display), elapsed)
                height, width = frame.image.shape[:2]
                row = dict(frame_id=frame.index, received_elapsed_s=frame.received_at - start,
                           age_at_start_ms=ages[-1], processing_ms=elapsed,
                           width_px=width, height_px=height, detected=int(box is not None))
                if box is not None:
                    x1, y1, x2, y2, confidence = box
                    row.update(u_px=(x1 + x2) / 2, v_px=(y1 + y2) / 2, confidence=confidence)
                    if detected == 0:
                        write_preview(args.out / "detected.png", frame.image, None, box)
                    detected += 1
                writer.writerow(row)
                processed += 1
    finally:
        stop.set()
        reader.join(timeout=1)
    if not processed or reader.is_alive():
        raise RuntimeError("No frames processed or capture could not close")
    if processed + buffer.discarded != buffer.received:
        raise RuntimeError("Frame accounting mismatch")
    details = describe_run(args, hashes)
    summary = {
        **details, **runtime, "status": "complete",
        "mode": "replay" if args.video else "camera",
        "buffer": "fifo-test" if args.fifo_test else "latest",
        "capture_limit": args.frames,
        "replay_fps": args.fps if args.video else None,
        "recording_nominal_fps": args.fps if args.record else None,
        "injected_delay_ms": args.delay_ms,
        "received": buffer.received, "processed": processed, "dropped": buffer.discarded,
        "detected": detected, "peak_pending": buffer.peak_pending,
        "age_at_start_ms_p95": float(np.percentile(ages, 95)),
        "age_at_start_ms_max": max(ages), "elapsed_s": monotonic() - start,
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Received {buffer.received}, processed {processed}, discarded {buffer.discarded}: {args.out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--video", type=Path, help="Replay a local file at --fps")
    inputs.add_argument("--usb", type=int)
    inputs.add_argument("--csi", action="store_true")
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--frames", type=int, default=180, help="Maximum frames read from input")
    parser.add_argument("--fps", type=float, default=30, help="Replay input frame rate")
    parser.add_argument("--delay-ms", type=int, default=0, help="Injected replay-only processing lag")
    parser.add_argument("--fifo-test", action="store_true", help="Benchmark an accumulating replay queue")
    parser.add_argument("--record", action="store_true", help="Record resized input frames as an MJPG file")
    parser.add_argument("--input-timeout-s", type=float, default=5)
    parser.add_argument("--preview-port", type=int, help="Optional loopback-only browser preview")
    parser.add_argument("--threads", type=int, help="Override the NCNN thread count in the profile")
    parser.set_defaults(demo=False, image=None, weights=None, imgsz=None, confidence=None,
                        native_ncnn=None)
    args = parser.parse_args()
    if args.frames < 1 or not 0 < args.fps <= 120 or not 0 < args.input_timeout_s <= 60:
        parser.error("Check frame limit, replay FPS (0–120) and input timeout (0–60 s)")
    if args.usb is not None and args.usb < 0:
        parser.error("--usb must be nonnegative")
    if args.video is not None and not args.video.is_file():
        parser.error("--video must be a readable local file")
    if args.delay_ms < 0 or (args.video is None and (args.delay_ms or args.fifo_test)):
        parser.error("Injected delay and FIFO benchmarking require video replay")
    if args.fifo_test and args.frames > 300:
        parser.error("FIFO benchmarking is limited to 300 frames to bound memory")
    if args.preview_port is not None and not 1024 <= args.preview_port <= 65535:
        parser.error("Preview port must be in 1024–65535")
    try:
        expected_hashes = resolve_settings(args)
        if not args.native_ncnn or not args.weights.is_dir() or args.threads < 1:
            raise ValueError("Use a native NCNN profile with a positive thread count")
        if not 0 < args.confidence <= 1 or args.imgsz < 32 or args.imgsz % 32:
            raise ValueError("Use a valid score and an NCNN image size that matches the export")
        if args.out.exists():
            raise ValueError("Output directory already exists")
        hashes = model_hashes(args.weights, expected_hashes)
        preview = nullcontext()
        if args.preview_port is not None:
            preview = PreviewServer(args.preview_port, replay=args.video is not None)
        with preview as server:
            run(args, hashes, server)
            if server is not None:
                server.finish()
    except (OSError, RuntimeError, ValueError, cv2.error) as exc:
        parser.exit(1, f"Stream observation failed: {exc}\n")


if __name__ == "__main__":
    main()
