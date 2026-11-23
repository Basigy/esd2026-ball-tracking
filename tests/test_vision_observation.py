"""Check the public observation command against known synthetic frames."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class VisionObservationChecks(unittest.TestCase):
    def run_demo(self, output, *options):
        result = subprocess.run(
            [sys.executable, "-m", "src.sensing.observe", "--demo", "--out", str(output), *options],
            cwd=ROOT, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with (output / "observations.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        return rows, json.loads((output / "summary.json").read_text())

    def test_detects_moving_ball_and_clears_coordinates_on_loss(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "demo"
            rows, summary = self.run_demo(output)
            self.assertEqual(len(rows), 120)
            self.assertEqual([int(row["tick"]) for row in rows], list(range(120)))
            for tick, row in enumerate(rows):
                with self.subTest(tick=tick):
                    if 40 <= tick < 60:
                        self.assertEqual((row["detected"], row["u_px"], row["v_px"]), ("0", "", ""))
                    else:
                        self.assertEqual(row["detected"], "1")
                        self.assertAlmostEqual(float(row["u_px"]), 36 + 2 * tick, delta=1)
            self.assertEqual((summary["detected_frames"], summary["no_detection_frames"]), (100, 20))
            self.assertTrue((output / "detected.png").is_file())
            self.assertTrue((output / "not-detected.png").is_file())

    def test_excluding_ball_color_changes_observations(self):
        with tempfile.TemporaryDirectory() as folder:
            rows, summary = self.run_demo(
                Path(folder) / "excluded", "--frames", "5",
                "--hsv-lower", "100", "85", "70", "--hsv-upper", "130", "255", "255",
            )
            self.assertEqual([row["detected"] for row in rows], ["0"] * 5)
            self.assertEqual(summary["settings"]["lower"], [100, 85, 70])
