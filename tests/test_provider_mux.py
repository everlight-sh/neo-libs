"""Independent TLS peers for the single-origin provider multiplexer."""
import socket
import ssl
import tempfile
import threading
import unittest
from pathlib import Path

from support import compile, run
from test_network import request
from test_provider_h2 import frame, exactly
from test_providers_more import sse
from tls_certificates import certificates


def response(word):
    return sse([{"id": word, "choices": [{"index": 0, "delta": {"content": word},
                                          "finish_reason": "stop"}]}, "[DONE]"], False)


def receive(c):
    head = exactly(c, 9)
    return head[3], head[4], int.from_bytes(head[5:], "big"), exactly(c, int.from_bytes(head[:3], "big"))


def headers(stream):
    return frame(1, 4, stream, b"\x88\x0f\x10\x11text/event-stream")


class Multiplex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = compile("tests/provider_mux.neo", "provider-mux")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        certificates(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def h2_requests(self, c, streams):
        bodies = {key: b"" for key in streams}
        ended = set()
        while len(ended) < len(streams):
            kind, flags, sid, block = receive(c)
            if kind not in (0, 1):
                continue
            self.assertIn(sid, streams)
            if kind == 0:
                bodies[sid] += block
            if flags & 1:
                ended.add(sid)
        self.assertEqual(bodies, {key: b"{}" for key in streams})

    def exchange(self, c, mode, again):
        if mode == "h1":
            for word in ("one", "later"):
                head, body = request(c)
                self.assertEqual(body, b"{}")
                self.assertTrue(head.startswith(b"POST /chat HTTP/1.1"))
                payload = response(word)
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nContent-Length: "
                          + str(len(payload)).encode() + b"\r\n\r\n" + payload)
            return
        self.assertEqual(exactly(c, 24), b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n")
        c.sendall(frame(4, 0, 0))
        self.h2_requests(c, (1,) if again else (1, 3))
        if mode == "recover":
            if again:
                c.sendall(headers(1) + frame(0, 1, 1, response("later")))
            return
        c.sendall(headers(1))
        if mode == "cancel":
            while True:
                typ, _, sid, code = receive(c)
                if typ == 3:
                    self.assertEqual((sid, int.from_bytes(code, "big")), (3, 8))
                    break
        elif mode == "goaway":
            c.sendall(frame(7, 0, 0, (1).to_bytes(4, "big") + bytes(4)))
        elif mode == "reset":
            c.sendall(frame(3, 0, 3, (7).to_bytes(4, "big")))
        else:
            c.sendall(headers(3) + frame(0, 0, 1, response("one")[:5])
                      + frame(0, 1, 3, response("two")))
        c.sendall(frame(0, 1, 1, response("one")[5:] if mode == "reuse" else response("one")))
        if mode == "reuse":
            self.h2_requests(c, (5,))
            c.sendall(headers(5) + frame(0, 1, 5, response("later")))

    def verify(self, mode, expected):
        errors = []
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        ctx.num_tickets = 0
        ctx.load_cert_chain(self.root / "leaf.pem", self.root / "leaf.key")
        protocol = "http/1.1" if mode == "h1" else "h2"
        ctx.set_alpn_protocols([protocol])
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            listener.settimeout(8)

            def serve():
                try:
                    for attempt in range(2 if mode == "recover" else 1):
                        raw, _ = listener.accept()
                        raw.settimeout(8)
                        with ctx.wrap_socket(raw, server_side=True) as c:
                            self.assertEqual(c.selected_alpn_protocol(), protocol)
                            self.exchange(c, mode, attempt > 0)
                            if mode != "recover" or attempt:
                                while c.recv(4096):
                                    pass
                except Exception as exc:
                    errors.append(exc)

            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            try:
                output = run(self.client, listener.getsockname()[1], self.root / "ca.der", mode)
            finally:
                thread.join(10)
                self.assertFalse(thread.is_alive())
                self.assertFalse(errors, errors)
            self.assertEqual(output.strip(), expected)

    def test_interleaved_and_reuse(self):
        self.verify("reuse", b"one/two 2 0 0 1")

    def test_cancel_leaves_sibling_live(self):
        self.verify("cancel", b"one/ 1 0 0 1")

    def test_goaway(self):
        self.verify("goaway", b"one/ 1 1 1 1")

    def test_refused_stream(self):
        self.verify("reset", b"one/ 1 1 1 1")

    def test_http1_fallback_reuse(self):
        self.verify("h1", b"one/ 1 0 0 1")

    def test_dropped_connection_no_replay(self):
        self.verify("recover", b"/ 0 2 0 2")
