import itertools
import json
import unittest

from support import compile, run


def event(kind, seq, **data):
    return {"type": "response." + kind, "sequence_number": seq, **data}


def encode(record, *, compact=True):
    return (
        b"data: "
        + json.dumps(
            record, ensure_ascii=False, separators=(",", ":") if compact else None
        ).encode()
        + b"\n\n"
    )


def text(seq, value, **extra):
    return encode(event("output_text.delta", seq, delta=value, **extra))


def complete(seq):
    return encode(event("completed", seq, response={"id": "r", "status": "completed"}))


CREATED = encode(event("created", 0, response={"id": "r"}))


class ProviderBatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary = compile("tests/provider_batch.neo", "provider-batch")

    def verify(self, body, expected=b"2"):
        result = run(self.binary, data=body, timeout=30)
        self.assertEqual(result.strip(), expected, body[:160])

    def test_short_and_long_strings(self):
        parts = [
            "",
            "a",
            "12345678",
            "123456789",
            "☕",
            "π😎",
            "a" * 7 + "☕",
            "😀😀",
            '"hi"',
            "word\n",
            "\\",
            "\t\r\b\f",
            "\x00",
            "€" * 40,
        ]
        self.verify(
            CREATED
            + b"".join(text(i, s) for i, s in enumerate(parts, 1))
            + complete(len(parts) + 1)
        )

    def test_permutations_extensions_and_framing(self):
        e = event("output_text.delta", 1, delta="hello")
        body = b"\xef\xbb\xbf" + CREATED
        for seq, order in enumerate(itertools.permutations(e), 1):
            e["sequence_number"] = seq
            body += encode({k: e[k] for k in order}, compact=seq % 2 == 0)
        body += b"event: response.output_text.delta\n" + text(7, " world")
        body += text(8, "☺", item_id="foo", output_index=0, content_index=0)
        body += b": heartbeat\nid: abc\nretry: 12\n" + text(9, "tail")
        body += text(10, "abc").replace(b',"delta"', b',\ndata: "delta"')
        body += text(11, "utf").replace(b'"utf"', b'"\\uD83D\\uDE00"')
        body += complete(12)
        for newline in (b"\n", b"\r\n", b"\r"):
            self.verify(body.replace(b"\n", newline))

    def test_shuffled_metadata(self):
        record = {
            "item_id": "id-π",
            "logprobs": [],
            "delta": "hi",
            "output_index": 0,
            "type": "response.output_text.delta",
            "sequence_number": 1,
            "content_index": 11,
            "obfuscation": "mixed",
        }
        raw = encode(record, compact=False)
        self.verify(CREATED + raw + text(2, "more") + complete(3))
        self.verify(CREATED + raw.replace(b'": ', b'":\t') + complete(2))
        for bad in [
            raw.replace(b"11,", b"01,"),
            raw.replace(b"[]", b"[,]"),
            raw.replace(b"mixed", b"\xff"),
            raw.replace(b'1, "content_index"', b'1e, "content_index"'),
        ]:
            self.verify(CREATED + bad + complete(2), b"1")

    def test_tools_separate_text_runs(self):
        item = {"type": "function_call", "name": "add", "id": "t", "call_id": "c"}
        args = '{"a":1,"b":2}'
        done = dict(item, status="completed", arguments=args)
        body = CREATED + text(1, "hi") + text(2, "!")
        body += encode(event("output_item.added", 3, output_index=0, item=item))
        body += encode(
            event(
                "function_call_arguments.delta",
                4,
                item_id="t",
                output_index=0,
                delta=args,
            )
        )
        body += encode(
            event(
                "function_call_arguments.done",
                5,
                item_id="t",
                output_index=0,
                arguments=args,
            )
        )
        body += encode(event("output_item.done", 6, output_index=0, item=done))
        self.verify(body + text(7, "bye") + text(8, "π") + complete(9))

    def test_invalid_records_and_terminal_order(self):
        raw = text(2, "X")
        prefix = CREATED + text(1, "ok")
        for value in (
            b"\\x",
            b"\\uD800",
            b"\xff",
            b"\xc0\x80",
            b"\xe2\x82",
            b"\x1f",
            b"\xed\xa0\x80",
            b"\xf4\x90\x80\x80",
        ):
            self.verify(prefix + raw.replace(b"X", value) + complete(3), b"1")
        for invalid in (
            raw.replace(b":2,", b":02,"),
            raw.replace(b":2,", b":-3,"),
            raw.replace(b":2,", b":9223372036854775808,"),
            text(1, "duplicate"),
            text(0, "backwards"),
            text(2, 123),
            complete(2) + text(3, "late"),
            encode(event("failed", 2)),
        ):
            self.verify(prefix + invalid + complete(4), b"1")
        self.verify(text(1, "missing id") + complete(2), b"1")
        self.verify(prefix + complete(2)[:-1], b"3")
        self.verify(prefix + complete(2)[:-1] + b"data: {}\n\n", b"1")

    def test_limits_and_boundaries(self):
        size = 1048576
        large = text(1, "x" * (size // 2)) + text(2, "y" * (size // 2 - 1))
        self.verify(CREATED + large + text(3, "a") + complete(4))
        self.verify(CREATED + large + text(3, "π") + complete(4), b"1")
        self.verify(
            CREATED
            + b"".join(text(i, "abcd😀") for i in range(1, 1501))
            + complete(1501)
        )
