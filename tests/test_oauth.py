import unittest
from support import compile, run

class OAuth(unittest.TestCase):
    def test_pkce_cookie_and_identity(self):
        self.assertIn(b'identity OK', run(compile('tests/oauth2.neo','oauth2')))
    def test_issuer_pinning_and_token_rotation(self):
        self.assertEqual(run(compile('tests/oauth_discovery.neo','oauth-discovery')),b'')
