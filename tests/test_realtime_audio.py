import unittest
from support import compile,run

class Duplex(unittest.TestCase):
    def test_pacing_interruption_recovery(self):
        self.assertEqual(run(compile('tests/realtime_audio.neo','realtime-audio')),b'42\n')
