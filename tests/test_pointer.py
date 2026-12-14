"""Affine pixel->tick pointer fit: recovery, rejection, positive control."""

import random
import unittest

from src.sensing.calib import AffinePointer, CalibrationError, fit_affine_pointer

TRUE_PAN = (-0.20, 0.01, 340.0)
TRUE_TILT = (0.02, 0.18, 280.0)


def synth(points, noise=0.0, seed=1):
    rng = random.Random(seed)
    out = []
    for u, v in points:
        pan = TRUE_PAN[0] * u + TRUE_PAN[1] * v + TRUE_PAN[2] + rng.gauss(0, noise)
        tilt = TRUE_TILT[0] * u + TRUE_TILT[1] * v + TRUE_TILT[2] + rng.gauss(0, noise)
        out.append((u, v, pan, tilt))
    return out


FIVE = [(160, 90), (80, 40), (240, 40), (80, 140), (240, 140)]


class PointerTest(unittest.TestCase):
    def test_recovers_known_mapping_with_noise_across_seeds(self):
        for seed in range(3):
            pointer = fit_affine_pointer(synth(FIVE, noise=0.5, seed=seed), "center")
            pan, tilt = pointer.to_ticks(200, 100)
            self.assertAlmostEqual(pan, -0.2 * 200 + 0.01 * 100 + 340, delta=1.5)
            self.assertAlmostEqual(tilt, 0.02 * 200 + 0.18 * 100 + 280, delta=1.5)
            self.assertLess(pointer.rms_ticks, 1.5)

    def test_positive_control_bad_pair_raises_residual(self):
        pairs = synth(FIVE)
        clean = fit_affine_pointer(pairs, "center")
        u, v, pan, tilt = pairs[2]
        pairs[2] = (u, v, pan + 20, tilt)
        corrupted = fit_affine_pointer(pairs, "center")
        self.assertLess(clean.rms_ticks, 1e-6)
        self.assertGreater(corrupted.max_ticks, 5)

    def test_too_few_pairs_rejected(self):
        with self.assertRaisesRegex(CalibrationError, "at least 5"):
            fit_affine_pointer(synth(FIVE[:4]), "center")

    def test_collinear_rejected(self):
        line = [(80 + 40 * i, 40 + 25 * i) for i in range(5)]
        with self.assertRaisesRegex(CalibrationError, "collinear"):
            fit_affine_pointer(synth(line), "center")

    def test_json_round_trip(self):
        pointer = fit_affine_pointer(synth(FIVE), "left")
        again = AffinePointer.from_json(pointer.to_json())
        self.assertEqual(again.to_ticks(10, 20), pointer.to_ticks(10, 20))
        self.assertEqual(again.pose, "left")


if __name__ == "__main__":
    unittest.main()
