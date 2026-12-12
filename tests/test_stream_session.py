"""Exercise native stdio and TLS without outside services or credentials."""

import json
import socket
import ssl
import tempfile
import threading
import unittest
from pathlib import Path

from support import compile, run
from test_network import request
from tls_certificates import certificates


class StreamSession(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary = compile("tests/stream_session.neo", "stream-session")

    def test_stdio(self):
        def message(method, ident=None, **params):
            obj = dict(jsonrpc="2.0", method=method, params=params)
            if ident is not None:
                obj["id"] = ident
            return json.dumps(obj).encode() + b"\n"

        data = b"".join(
            [
                message("tools/list", 1),
                message("initialize", 2),
                message("notifications/initialized"),
                message("tools/list", "three"),
                message("tools/call", 4, name="missing", arguments={}),
                message("tools/call", 5, name="echo", arguments={"value": "hi\nπ"}),
                message("ping", 6),
                message("tools/call", 7, name="echo", arguments=[]),
            ]
        )
        results = list(map(json.loads, run(self.binary, "mcp", data=data).splitlines()))
        self.assertEqual([x["id"] for x in results], [1, 2, "three", 4, 5, 6, 7])
        self.assertIn("error", results[0])
        self.assertEqual(results[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(results[2]["result"]["tools"][0]["name"], "echo")
        self.assertEqual(results[3]["error"]["code"], -32602)
        self.assertEqual(results[4]["result"]["content"][0]["text"], "hi\nπ")
        self.assertEqual(results[5]["result"], {})
        self.assertEqual(results[6]["error"]["code"], -32602)

    def test_closed_success_and_truncated_body(self):
        with tempfile.TemporaryDirectory() as temp, socket.socket() as listener:
            root = Path(temp)
            certificates(root)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(root / "leaf.pem", root / "leaf.key")
            ctx.num_tickets = 0
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            listener.settimeout(7)
            errors = []

            def serve():
                try:
                    for plan in [("keep", "close"), ("truncated",), ("close",)]:
                        sock, _ = listener.accept()
                        sock.settimeout(5)
                        with ctx.wrap_socket(sock, server_side=True) as conn:
                            for action in plan:
                                header, body = request(conn)
                                self.assertEqual(body, b"{}")
                                self.assertNotIn(b"connection: close", header.lower())
                                data = b'data: {"type":"response.created","sequence_number":0,"response":{"id":"r"}}\n\ndata: {"type":"response.output_text.delta","sequence_number":1,"delta":"hel"}\n\ndata: {"type":"response.output_text.delta","sequence_number":2,"delta":"lo"}\n\ndata: {"type":"response.completed","sequence_number":3,"response":{"id":"r","status":"completed"}}\n\n'
                                extra = (
                                    b"Connection: close\r\n"
                                    if action == "close"
                                    else b""
                                )
                                conn.sendall(
                                    b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n"
                                    + extra
                                    + b"\r\n%x\r\n" % len(data)
                                    + data
                                    + b"\r\n"
                                )
                                if action != "truncated":
                                    conn.sendall(b"0\r\n\r\n")
                except Exception as exc:
                    errors.append(exc)

            peer = threading.Thread(target=serve, daemon=True)
            peer.start()
            output = run(self.binary, listener.getsockname()[1], root / "ca.der", 4)
            peer.join(8)
            self.assertFalse(peer.is_alive())
            self.assertFalse(errors, errors)
            self.assertEqual(
                output.splitlines(),
                [b"1 ok keep", b"1 ok close", b"2 failed close", b"3 ok close"],
            )
