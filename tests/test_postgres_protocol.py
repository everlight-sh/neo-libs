import unittest
import postgres_peer

class PostgresProtocol(unittest.TestCase):
    def test_scram_binary_bind_copy_and_reuse(self):
        postgres_peer.main()
