"""Versioned settings and model integrity checks for recorded-video experiments."""

from hashlib import sha256
import json
from pathlib import Path
import re


NCNN_EXPORT_FILES = ("model.ncnn.param", "model.ncnn.bin", "metadata.yaml")
DEFAULTS = {"imgsz": 320, "confidence": 0.25, "native_ncnn": False, "threads": 2}


def hash_file(path: Path):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_profile(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    fields = {"weights", "model_files_sha256", *DEFAULTS}
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError("Profile must contain weights, model_files_sha256, imgsz, confidence, native_ncnn and threads")
    if not isinstance(data["weights"], str) or not data["weights"].strip():
        raise ValueError("Profile weights must be a local path")
    for name in ("imgsz", "threads"):
        if type(data[name]) is not int:
            raise ValueError(f"Profile {name} must be an integer")
    if type(data["confidence"]) not in (int, float) or type(data["native_ncnn"]) is not bool:
        raise ValueError("Profile confidence must be numeric and native_ncnn must be boolean")
    hashes = data["model_files_sha256"]
    if not isinstance(hashes, dict) or not hashes or any(
        not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None
        for digest in hashes.values()
    ):
        raise ValueError("Profile model_files_sha256 must contain valid SHA-256 values")
    return data


def resolve_settings(args):
    data = load_profile(args.profile) if args.profile else {}
    for name, default in DEFAULTS.items():
        if getattr(args, name) is None:
            setattr(args, name, data.get(name, default))
    if args.weights is None and data:
        args.weights = Path(data["weights"])
    return data.get("model_files_sha256")


def model_hashes(weights: Path, expected):
    if weights.is_dir():
        files = [weights / name for name in NCNN_EXPORT_FILES]
    elif weights.suffix == ".pt":
        files = [weights]
    else:
        raise ValueError("--weights must be a local .pt file or NCNN model directory")
    actual = {}
    for file in files:
        if not file.is_file():
            raise ValueError(f"Model file missing: {file}")
        actual[file.name] = hash_file(file)
    if expected is not None:
        if actual.keys() != expected.keys():
            raise ValueError("Model files do not match the selected profile")
        mismatches = [name for name in actual if actual[name] != expected[name]]
        if mismatches:
            raise ValueError(f"Model checksum differs: {', '.join(mismatches)}. Recopy the matching export.")
    return actual
