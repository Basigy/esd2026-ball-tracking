"""Read the supported YOLO26 COCO export on CPU without PyTorch."""

from pathlib import Path

import cv2
import numpy as np


class NcnnBallDetector:
    """Return the highest scoring sports-ball box from a local YOLO26 export."""

    def __init__(self, folder: Path, size: int, confidence: float, threads: int):
        try:
            import ncnn
            from yaml import safe_load
        except ImportError as exc:
            raise RuntimeError("Install requirements-ncnn.txt for native NCNN") from exc
        meta = safe_load((folder / "metadata.yaml").read_text(encoding="utf-8"))
        if not isinstance(meta, dict) or meta.get("task") != "detect" or meta.get("imgsz") != [size, size]:
            raise ValueError("The NCNN export must be a detector matching --imgsz")
        names = meta.get("names", {})
        if not isinstance(names, dict) or len(names) != 80 or names.get(32) != "sports ball":
            raise ValueError("Use the supported YOLO26n COCO export with 80 classes")
        net = ncnn.Net()
        net.opt.num_threads = threads
        if net.load_param(str(folder / "model.ncnn.param")) != 0:
            raise RuntimeError("Cannot load NCNN parameters")
        if net.load_model(str(folder / "model.ncnn.bin")) != 0:
            raise RuntimeError("Cannot load NCNN weights")
        self.net = net
        self.module = ncnn
        self.version = ncnn.__version__
        self.size = size
        self.confidence = confidence
        self.class_id = 32

    def __call__(self, frame):
        height, width = frame.shape[:2]
        scale = min(self.size / width, self.size / height)
        new_width, new_height = round(width * scale), round(height * scale)
        scaled = cv2.resize(frame, (new_width, new_height), interpolation=cv2.INTER_LINEAR)
        left = (self.size - new_width) // 2
        top = (self.size - new_height) // 2
        padded = np.full((self.size, self.size, 3), 114, dtype=np.uint8)
        padded[top:top + new_height, left:left + new_width] = scaled
        rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
        tensor = np.ascontiguousarray(rgb.transpose(2, 0, 1), dtype=np.float32) / 255
        with self.net.create_extractor() as extractor:
            if extractor.input("in0", self.module.Mat(tensor)) != 0:
                raise RuntimeError("NCNN rejected the image tensor")
            status, output = extractor.extract("out0")
            if status != 0:
                raise RuntimeError(f"NCNN prediction failed: {status}")
            predictions = np.array(output)
        if predictions.ndim != 2 or predictions.shape[0] != 84:
            raise RuntimeError("Unexpected NCNN output layout. Use the tested YOLO26n export.")
        scores = predictions[4:]
        confidence = scores[self.class_id]
        indices = np.flatnonzero((scores.argmax(axis=0) == self.class_id) & (confidence > self.confidence))
        if not indices.size:
            return None
        best = indices[confidence[indices].argmax()]
        cx, cy, w, h = predictions[:4, best]
        x1 = np.clip((cx - w / 2 - left) / scale, 0, width)
        x2 = np.clip((cx + w / 2 - left) / scale, 0, width)
        y1 = np.clip((cy - h / 2 - top) / scale, 0, height)
        y2 = np.clip((cy + h / 2 - top) / scale, 0, height)
        return [float(x1), float(y1), float(x2), float(y2), float(confidence[best])]
