import json
import unittest
from support import compile, run


class Continuation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = compile('bench/stream/continue.neo', 'continuation')

    def test_exact_budget_and_validated_arrays(self):
        for history in [[], [None], ['π', 3, {'nested': [True, '[,]']}], [{'text': 'a' * 100}] * 1000]:
            data = json.dumps(history, ensure_ascii=False, indent=1).encode()
            result = run(self.client, 7, 0, data=data)
            self.assertEqual(json.loads(result), history + [{'kind': 'new'}] * 7)

    def test_compact_output_matches_rebuild(self):
        data = b'[null,{"k":true},42]'
        self.assertEqual(run(self.client, 64, 0, data=data), run(self.client, 64, 1, data=data))
