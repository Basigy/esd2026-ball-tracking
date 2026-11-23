"""Verify that a damaged model is rejected before native inference."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from src.sensing.run_profile import NCNN_EXPORT_FILES, hash_file


ROOT = Path(__file__).resolve().parents[1]


class PreflightChecks(unittest.TestCase):
    def test_profile_rejects_truncated_weights_before_predictor_load(self):
        with TemporaryDirectory() as folder:
            tmp = Path(folder)
            model = tmp / "model"
            model.mkdir()
            for name in NCNN_EXPORT_FILES:
                (model / name).write_bytes(b"fixture model data")
            profile = tmp / "profile.json"
            profile.write_text(json.dumps({
                "weights": str(model),
                "native_ncnn": True,
                "imgsz": 320,
                "confidence": 0.25,
                "threads": 2,
                "model_files_sha256": {name: hash_file(model / name) for name in NCNN_EXPORT_FILES},
            }))
            (model / "model.ncnn.bin").write_bytes(b"truncated")
            media = tmp / "input.avi"
            media.touch()
            result = subprocess.run(
                [sys.executable, "-m", "src.sensing.compare_detectors", "--profile", str(profile),
                 "--video", str(media), "--preflight"],
                cwd=ROOT, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("Model checksum differs: model.ncnn.bin", result.stderr)
