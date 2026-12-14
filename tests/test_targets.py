"""Multi-box NMS and A/B assignment without the NCNN runtime."""

import unittest

import numpy as np

from src.control.targets import Ball, TargetTracker, assign_left_to_right
from src.sensing.native_ncnn import decode_ball_boxes, nms


def prediction_columns(columns):
    """Build an 84xN YOLO output; each column (cx, cy, w, h, ball_score)."""
    out = np.zeros((84, len(columns)), dtype=np.float32)
    for index, (cx, cy, w, h, score) in enumerate(columns):
        out[:4, index] = (cx, cy, w, h)
        out[4 + 32, index] = score
    return out


class NmsTest(unittest.TestCase):
    def test_overlapping_boxes_collapse_and_separate_balls_remain(self):
        preds = prediction_columns([
            (100, 100, 20, 20, 0.9), (102, 101, 20, 20, 0.8),  # same ball
            (200, 100, 20, 20, 0.7),                           # second ball
            (300, 100, 20, 20, 0.1),                           # under threshold
        ])
        boxes = decode_ball_boxes(preds, 32, 0.25, 1.0, 0, 0, 320, 320)
        self.assertEqual(len(boxes), 2)
        self.assertAlmostEqual(boxes[0][4], 0.9, places=5)

    def test_positive_control_without_nms_keeps_duplicates(self):
        preds = prediction_columns([(100, 100, 20, 20, 0.9), (102, 101, 20, 20, 0.8), (200, 100, 20, 20, 0.7)])
        boxes = decode_ball_boxes(preds, 32, 0.25, 1.0, 0, 0, 320, 320, iou=1.0)
        self.assertEqual(len(boxes), 3)

    def test_other_class_winner_is_ignored(self):
        preds = prediction_columns([(100, 100, 20, 20, 0.6)])
        preds[4 + 0, 0] = 0.9  # person scores higher than ball
        self.assertEqual(decode_ball_boxes(preds, 32, 0.25, 1.0, 0, 0, 320, 320), [])

    def test_letterbox_offsets_are_removed(self):
        preds = prediction_columns([(170, 100, 20, 20, 0.9)])
        (box,) = decode_ball_boxes(preds, 32, 0.25, 0.5, 10, 0, 640, 360)
        self.assertAlmostEqual((box[0] + box[2]) / 2, 320.0)

    def test_nms_sorts_by_score(self):
        kept = nms([[0, 0, 10, 10, 0.2], [50, 0, 60, 10, 0.9]])
        self.assertEqual([b[4] for b in kept], [0.9, 0.2])


class AbAssignmentTest(unittest.TestCase):
    def test_left_ball_is_a(self):
        roles = assign_left_to_right([Ball(250, 90, 10, 0.9), Ball(60, 100, 10, 0.5)])
        self.assertEqual(roles["A"].u, 60)
        self.assertEqual(roles["B"].u, 250)

    def test_single_ball_keeps_nearest_role(self):
        tracker = TargetTracker(gate_px=30)
        tracker.update([Ball(60, 100, 10, 0.9), Ball(250, 90, 10, 0.9)])
        self.assertEqual(list(tracker.update([Ball(255, 92, 10, 0.9)])), ["B"])
        self.assertEqual(list(tracker.update([Ball(62, 101, 10, 0.9)])), ["A"])

    def test_single_ball_outside_gate_is_unassigned(self):
        tracker = TargetTracker(gate_px=30)
        tracker.update([Ball(60, 100, 10, 0.9), Ball(250, 90, 10, 0.9)])
        self.assertEqual(tracker.update([Ball(160, 40, 10, 0.9)]), {})

    def test_box_to_ball_center_and_radius(self):
        ball = Ball.from_box([10, 20, 30, 44, 0.5])
        self.assertEqual((ball.u, ball.v, ball.r), (20, 32, 12))


if __name__ == "__main__":
    unittest.main()
