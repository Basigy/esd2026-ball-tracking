import unittest

import cv2
import numpy as np

from src.sensing.ball_color import ColorCheckedDetector, color_boxes, tennis_mask


def hsv_frame(bg_hsv, disks):
    img = np.zeros((180, 320, 3), np.uint8)
    img[:] = bg_hsv
    for (u, v, r), hsv in disks:
        cv2.circle(img, (u, v), r, hsv, -1)
    return cv2.cvtColor(img, cv2.COLOR_HSV2BGR)


BALL = (34, 205, 215)   # site frames 2026-12-15: ball felt
WALL = (25, 170, 140)   # site frames: yellow wall


class FakeYolo:
    confidence = 0.25

    def __init__(self, boxes):
        self.boxes = boxes

    def detect_all(self, frame):
        return [b for b in self.boxes if b[4] > self.confidence]


class BallColorTest(unittest.TestCase):
    def test_ball_on_yellow_wall_is_found_and_wall_disk_is_not(self):
        frame = hsv_frame(WALL, [((150, 120, 20), BALL)])
        boxes = color_boxes(tennis_mask(frame))
        self.assertEqual(len(boxes), 1)
        self.assertLess(abs((boxes[0][0] + boxes[0][2]) / 2 - 150), 3)
        control = hsv_frame((0, 0, 200), [((150, 120, 20), WALL)])   # positive control: wall hue
        self.assertEqual(color_boxes(tennis_mask(control)), [])

    def test_weak_yolo_box_kept_only_where_the_colour_agrees(self):
        frame = hsv_frame((0, 0, 200), [((150, 120, 20), BALL)])
        yolo = FakeYolo([[130, 100, 170, 140, 0.12], [20, 20, 60, 60, 0.12]])
        det = ColorCheckedDetector(yolo, 0.25)
        boxes = det.detect_all(frame)
        self.assertEqual([b[0] for b in boxes], [130])
        self.assertEqual(det.last_source, "yolo")

    def test_colour_fills_a_frame_yolo_missed(self):
        frame = hsv_frame((0, 0, 200), [((150, 120, 20), BALL)])
        det = ColorCheckedDetector(FakeYolo([]), 0.25)
        self.assertEqual(len(det.detect_all(frame)), 1)
        self.assertEqual(det.last_source, "color")
        self.assertEqual(det.detect_all(hsv_frame((0, 0, 200), [])), [])


if __name__ == "__main__":
    unittest.main()
