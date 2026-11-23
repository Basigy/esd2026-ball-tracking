"""Check the buffering choice and capture shutdown contract."""

import unittest

from src.sensing.stream_observe import FrameBuffer


class FrameBufferChecks(unittest.TestCase):
    def test_processes_last_frame_after_clean_end_and_discards_earlier_pending_frames(self):
        buffer = FrameBuffer()
        for index in range(5):
            buffer.put(index)
        buffer.close()
        self.assertEqual(buffer.get(0), 4)
        self.assertIsNone(buffer.get(0))
        self.assertEqual((buffer.received, buffer.discarded, buffer.peak_pending), (5, 4, 1))

    def test_input_failure_is_reported_instead_of_returning_an_old_frame(self):
        buffer = FrameBuffer()
        buffer.put(0)
        buffer.close(RuntimeError("unplugged"))
        with self.assertRaisesRegex(RuntimeError, "Input stopped: unplugged"):
            buffer.get(0)
