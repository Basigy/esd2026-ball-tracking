import unittest
from pathlib import Path

from src.sensing.calib import AffinePointer
from tools.make_baseline_pointer import baseline


class BaselinePointerTest(unittest.TestCase):
    def test_every_pixel_maps_to_home(self):
        pointer = AffinePointer.from_json(baseline(Path(__file__).parent / "fixtures" / "axis-limits-test.json"))
        self.assertEqual(pointer.to_ticks(0, 0), (307.0, 307.0))
        self.assertEqual(pointer.to_ticks(300, 170), (307.0, 307.0))


if __name__ == "__main__":
    unittest.main()
