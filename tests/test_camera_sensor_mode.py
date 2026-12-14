"""Choose the IMX708 full-field mode instead of its faster center crop."""

import unittest

from src.sensing.observe import widest_sensor_setting


class CameraSensorModeChecks(unittest.TestCase):
    def test_prefers_full_field_then_cheaper_readout(self):
        modes = [
            {"size": (1536, 864), "bit_depth": 10,
             "crop_limits": (768, 432, 3072, 1728)},
            {"size": (2304, 1296), "bit_depth": 10,
             "crop_limits": (0, 0, 4608, 2592)},
            {"size": (4608, 2592), "bit_depth": 10,
             "crop_limits": (0, 0, 4608, 2592)},
        ]
        self.assertEqual(
            widest_sensor_setting(modes),
            {"output_size": (2304, 1296), "bit_depth": 10},
        )
        self.assertEqual(
            widest_sensor_setting(modes, prefer_detail=True),
            {"output_size": (4608, 2592), "bit_depth": 10},
        )

    def test_rejects_unreported_crop_instead_of_silently_zooming(self):
        with self.assertRaisesRegex(RuntimeError, "crop limits"):
            widest_sensor_setting([{"size": (1536, 864), "bit_depth": 10}])
