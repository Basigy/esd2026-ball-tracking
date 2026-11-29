"""Entry point for the offline Pi check zipapp built with a trusted NCNN wheel."""

import hashlib
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile


WHEEL = "ncnn-1.0.20261020-cp313-cp313-manylinux_2_31_armv7l.whl"
WHEEL_SHA256 = "408f1915fcbae67362a3d3ad0d8863c021cd775fe43c0ffb4ab418d4055e3a4c"


def stage_files(archive, folder):
    profile = json.loads(archive.read("profile.json"))
    for name, checksum in profile["model_files_sha256"].items():
        data = archive.read("model/" + name)
        if hashlib.sha256(data).hexdigest() != checksum:
            raise ValueError(f"Model checksum mismatch: {name}")
        (folder / name).write_bytes(data)
    wheel = archive.read(WHEEL)
    if hashlib.sha256(wheel).hexdigest() != WHEEL_SHA256:
        raise ValueError("NCNN wheel checksum mismatch")
    wheel_path = folder / WHEEL
    wheel_path.write_bytes(wheel)
    with ZipFile(wheel_path) as distribution:
        distribution.extractall(folder / "wheel")
    return profile, archive.read("frame.rgb")


def infer(folder, profile, pixels):
    sys.path.insert(0, str(folder / "wheel"))
    import ncnn

    size = profile["imgsz"]
    if len(pixels) != size * size * 3:
        raise ValueError("Unexpected RGB frame size")
    net = ncnn.Net()
    net.opt.num_threads = profile["threads"]
    if net.load_param(str(folder / "model.ncnn.param")) != 0:
        raise RuntimeError("NCNN could not read the model parameters")
    if net.load_model(str(folder / "model.ncnn.bin")) != 0:
        raise RuntimeError("NCNN could not read the model weights")
    image = ncnn.Mat.from_pixels(pixels, ncnn.Mat.PixelType.PIXEL_RGB, size, size)
    image.substract_mean_normalize([], [1 / 255] * 3)
    with net.create_extractor() as extractor:
        if extractor.input("in0", image) != 0:
            raise RuntimeError("NCNN rejected the frame")
        started = perf_counter()
        code, output = extractor.extract("out0")
        elapsed_ms = (perf_counter() - started) * 1000
        predictions = memoryview(output)
        if code != 0 or predictions.ndim != 2 or predictions.shape[0] != 84:
            raise RuntimeError("Unexpected YOLO26n output")
        sports_ball = 36
        best = max(
            (score for index in range(predictions.shape[1])
             if (score := predictions[sports_ball, index]) > profile["confidence"]
             and all(score >= predictions[row, index] for row in range(4, 84))),
            default=0,
        )
    return {
        "status": "ready",
        "python_bits": struct.calcsize("P") * 8,
        "ncnn": ncnn.__version__,
        "input_size": size,
        "recorded_frame_detected": best > 0,
        "confidence": round(best, 4),
        "inference_ms": round(elapsed_ms, 1),
    }


def main():
    if sys.version_info[:2] != (3, 13) or struct.calcsize("P") != 4:
        raise SystemExit("Run this archive on the 32-bit Pi with Python 3.13.")
    with TemporaryDirectory(prefix="esd-ncnn-") as directory, ZipFile(sys.argv[0]) as archive:
        folder = Path(directory)
        profile, pixels = stage_files(archive, folder)
        print(json.dumps(infer(folder, profile, pixels), indent=2))


if __name__ == "__main__":
    main()
