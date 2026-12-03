import importlib.util
import unittest

class StreamingContract(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('cantante.streaming.audio_stream'), 'Falta reproducción progresiva')

    def test_play_before_turn_finishes(self):
        from cantante.streaming.audio_stream import PCMQueue
        q = PCMQueue(sample_rate=24000)
        q.push(b'\x00\x10' * 480)
        block, level = q.read(480)
        self.assertEqual(len(block), 960)
        self.assertGreater(level, 0)
        self.assertEqual(q.pending_bytes, 0)

    def test_interrupt_drops_pending_speech(self):
        from cantante.streaming.audio_stream import PCMQueue
        q = PCMQueue()
        q.push(b'\xff\x7f' * 480)
        q.clear()
        block, level = q.read(480)
        self.assertEqual(block, bytes(960))
        self.assertEqual(level, 0)

    def test_queue_does_not_accumulate_unbounded_latency(self):
        from cantante.streaming.audio_stream import PCMQueue
        q = PCMQueue(sample_rate=24000, max_seconds=2)
        with self.assertRaises(BufferError):
            q.push(bytes(24000 * 2 * 3))
        self.assertEqual(q.pending_bytes, 0)

    def test_partial_read_keeps_samples_and_pads_silence(self):
        from cantante.streaming.audio_stream import PCMQueue
        q = PCMQueue()
        q.push(b'\x00\x10' * 600)
        first, _ = q.read(480)
        second, _ = q.read(480)
        self.assertEqual(first, b'\x00\x10' * 480)
        self.assertEqual(second, b'\x00\x10' * 120 + bytes(720))

if __name__ == '__main__':
    unittest.main()
