"""Create labeled composites for a controlled apparent ball-size experiment."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


DIAMETERS_320 = (8, 16, 24, 40, 64)
SOURCES = ("tennis-ball-ground.jpg", "tennis-ball-type.jpg")


def build_probe(inputs, out):
    manifest_path = Path("tests/fixtures/tennis-screening.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows = {row["file"]: row for row in manifest}
    textures = {}
    for filename in SOURCES:
        image = cv2.imread(str(inputs / filename))
        if image is None:
            raise ValueError(f"Cannot read {filename}")
        row = rows[filename]
        u, v, diameter = row["ball"]
        scale_x = image.shape[1] / 320
        scale_y = image.shape[0] / row["height_320"]
        patch_size = (round(diameter * scale_x), round(diameter * scale_y))
        center = (u * scale_x, v * scale_y)
        textures[filename] = cv2.getRectSubPix(image, patch_size, center)

    out.mkdir(parents=True, exist_ok=False)
    labels = []
    for filename, texture in textures.items():
        for scene in range(2):
            background = np.full((360, 640, 3), (62, 55, 46), dtype=np.uint8)
            u, v = ((120, 95) if scene == 0 else (222, 99))
            if scene == 1:
                noise = np.random.default_rng(71).normal(0, 14, background.shape)
                background = np.clip(background + noise, 0, 255).astype(np.uint8)
                cv2.line(background, (0, 267), (640, 228), (130, 126, 112), 4)
            for diameter in DIAMETERS_320:
                size = diameter * 2
                ball = cv2.resize(texture, (size, size), interpolation=cv2.INTER_AREA)
                mask = np.zeros((size, size), dtype=np.uint8)
                cv2.circle(mask, (diameter, diameter), diameter - 1, 255, -1, cv2.LINE_AA)
                alpha = mask[:, :, None].astype(np.float32) / 255
                frame = background.copy()
                x, y = 2 * u - diameter, 2 * v - diameter
                roi = frame[y:y + size, x:x + size]
                roi[:] = np.rint(ball * alpha + roi * (1 - alpha)).astype(np.uint8)
                name = f"{Path(filename).stem}-scene{scene}-d{diameter:02}.png"
                if not cv2.imwrite(str(out / name), frame):
                    raise OSError(f"Cannot write {name}")
                labels.append({"file": name, "split": "size-probe", "height_320": 180,
                               "ball": [u, v, diameter], "source": rows[filename]["source"]})
    (out / "manifest.json").write_text(json.dumps(labels, indent=2) + "\n", encoding="utf-8")
    print(f"Created {len(labels)} labeled composites in {out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        build_probe(args.inputs, args.out)
    except (ValueError, OSError, cv2.error) as exc:
        parser.exit(1, f"Size probe failed: {exc}\n")


if __name__ == "__main__":
    main()
