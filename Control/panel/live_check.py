"""LiveState: kicks, tempo and freshness from `# dmx` cue lines. Run: python Control/panel/live_check.py"""
import unittest

from live import LiveState


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def cue(seq, hits, age=0.0, bass=0.5, version="1", session="abc", extra=""):
    return f"# dmx {version} {session} {seq*10} {seq} {hits} {age} {bass} 1 0.5 0 3 2 0.8{extra}"


class LiveCheck(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.live = LiveState(self.clock)

    def test_kicks_and_tempo(self):
        seq = 0
        hits = 5
        self.assertTrue(self.live.feed(cue(seq, hits)))
        self.assertEqual(self.live.kicks, 0)          # baseline, not a kick
        for _ in range(8):
            for _ in range(12):                       # 40 Hz cues, a kick every 0.5 s (120 BPM)
                self.clock.t += 0.5 / 12
                seq += 1
                self.live.feed(cue(seq, hits))
            hits += 1
            self.live.feed(cue(seq + 1, hits))
            seq += 1
        self.assertEqual(self.live.kicks, 8)
        self.assertAlmostEqual(self.live.bpm(), 120, delta=2)
        self.assertGreater(self.live.kick_flash(), 0.5)
        self.assertTrue(self.live.fresh())
        self.assertEqual(self.live.rgb, (1.0, 0.5, 0.0))

    def test_skipped_kick_still_reads_the_tempo(self):
        hits = 0
        self.live.feed(cue(0, hits))
        for i, gap in enumerate((0.5, 0.5, 1.0, 0.5, 0.5, 0.5)):
            self.clock.t += gap
            hits += 1
            self.live.feed(cue(i + 1, hits))
        self.assertAlmostEqual(self.live.bpm(), 120, delta=2)

    def test_reconnect_does_not_replay_hits(self):
        self.live.feed(cue(1, 10))
        self.clock.t += 5
        self.live.feed(cue(2, 30))
        self.assertEqual(self.live.kicks, 0)
        self.live.feed(cue(1, 99, session="new"))
        self.assertEqual(self.live.kicks, 0)

    def test_stale_and_bad_lines(self):
        self.assertFalse(self.live.feed("# dmx 1 abc nope"))
        self.assertFalse(self.live.feed("ok effect 3"))
        self.assertTrue(self.live.feed(cue(1, 0, version="2", extra=" 0.1 0.2 0.3")))
        self.clock.t += 2
        self.assertFalse(self.live.fresh())
        self.assertIsNone(self.live.bpm())


if __name__ == "__main__":
    unittest.main()
