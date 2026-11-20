"""Software-only checks for the imported checker and unconfigured rig.

Synthetic CSVs validate the checker; they are not experimental performance data.
"""
import csv
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class BootstrapChecks(unittest.TestCase):
    def check_log(self, omitted=None):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.csv"
            with path.open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["t", "tick"])
                for tick in range(101):
                    if tick != omitted:
                        writer.writerow([tick / 10, tick])
            return subprocess.run(
                [sys.executable, str(ROOT / "tools/check_log.py"), str(path), "--rate", "10"],
                capture_output=True, text=True, check=False,
            )

    def test_checker_accepts_complete_synthetic_log(self):
        result = self.check_log()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stdout.startswith("PASS"), result.stdout)

    def test_checker_rejects_dropped_synthetic_sample(self):
        result = self.check_log(omitted=50)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertTrue(result.stdout.startswith("VOID"), result.stdout)
        self.assertIn("tick does not advance", result.stdout)

    def test_unconfigured_rig_cannot_supply_operating_limits(self):
        spec = importlib.util.spec_from_file_location("rig_limits", ROOT / "hw/limits.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(len(module.AXES), 4)
        self.assertTrue(all(value is None for value in module.AXIS_LIMITS_DEG.values()))
        with self.assertRaisesRegex(RuntimeError, "unconfigured"):
            module.require_configured_limits()


if __name__ == "__main__":
    unittest.main()
