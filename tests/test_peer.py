import unittest
from support import compile,run

class PeerConnection(unittest.TestCase):
    def test_nomination_fingerprint_media_and_replay(self):
        self.assertEqual(run(compile('tests/peer.neo','peer-connection')),b'42\n')
