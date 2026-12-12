"""Build the independent Pion peer in tests/peers/channel and set NEO_CHANNEL_PEER."""
import os
import subprocess
import unittest

from support import RUNNER, compile

PEER = os.environ.get('NEO_CHANNEL_PEER')


@unittest.skipUnless(PEER, 'set NEO_CHANNEL_PEER to a built Pion channel peer')
class ChannelTests(unittest.TestCase):
    def test_pion_ordered_text_and_binary(self):
        binary = compile('tests/channel.neo', 'channel')
        r, w = os.pipe()
        with os.fdopen(r, 'rb') as reader, os.fdopen(w, 'wb') as writer:
            with subprocess.Popen([PEER], stdin=reader, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as peer:
                reader.close()
                try:
                    client = subprocess.run(RUNNER + [str(binary)], stdin=peer.stdout,
                                            stdout=writer, stderr=subprocess.PIPE, timeout=10)
                    writer.close()
                    self.assertEqual(client.returncode, 0, client.stderr)
                    status = peer.wait(timeout=4)
                    self.assertEqual(status, 0, peer.stderr.read())
                finally:
                    if peer.poll() is None:
                        peer.kill()
