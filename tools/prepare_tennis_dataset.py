"""Build a local YOLO dataset from reviewed frame annotations in one clip."""

import argparse
import csv
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import yaml


SPLITS = ("train", "val", "test")


def read_annotations(path):
    annotations = {}
    with path.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            index = int(row["frame"])
            split = row["split"]
            if index < 0 or index in annotations or split not in SPLITS:
                raise ValueError(f"Invalid frame index or split: {row}")
            box = tuple(float(row[key]) for key in ("cx", "cy", "width", "height")) if row["cx"] else ()
            if box:
                cx, cy, width, height = box
                if not (0 < width <= 1 and 0 < height <= 1
                        and width / 2 <= cx <= 1 - width / 2 + 1e-8
                        and height / 2 <= cy <= 1 - height / 2 + 1e-8):
                    raise ValueError(f"Bounding box outside image: {row}")
            elif any(row[key] for key in ("cy", "width", "height")):
                raise ValueError(f"Incomplete bounding box: {row}")
            annotations[index] = (split, box)
    for split in SPLITS:
        if not any(label_split == split and box for label_split, box in annotations.values()):
            raise ValueError(f"Missing positive annotation in {split}")
    return annotations


def prepare(video, labels, output):
    annotations = read_annotations(labels)
    output = output.resolve()
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix="tennis-dataset-", dir=output.parent) as temporary:
        dataset = Path(temporary) / "dataset"
        for split in SPLITS:
            (dataset / "images" / split).mkdir(parents=True)
            (dataset / "labels" / split).mkdir(parents=True)
        capture = cv2.VideoCapture(str(video))
        try:
            for index in range(max(annotations) + 1):
                ok, image = capture.read()
                if not ok:
                    raise ValueError(f"Could not decode frame {index} from {video.name}")
                if index not in annotations:
                    continue
                split, box = annotations[index]
                stem = f"frame-{index:06d}"
                if not cv2.imwrite(str(dataset / "images" / split / f"{stem}.jpg"), image):
                    raise OSError(f"Could not write frame {index}")
                label = "0 " + " ".join(f"{value:.8f}" for value in box) + "\n" if box else ""
                (dataset / "labels" / split / f"{stem}.txt").write_text(label, encoding="utf-8")
        finally:
            capture.release()

        data = {"path": str(output), **{split: f"images/{split}" for split in SPLITS},
                "names": {0: "tennis_ball"}}
        (dataset / "data.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        dataset.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.video, args.labels, args.output)
