"""Two concurrent requests to a loopback TLS peer. No live credentials."""
import json
from pathlib import Path
import random
import resource
import socket
import ssl
import statistics
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_network import request
from test_provider_mux import frame, headers, receive, response, exactly, certificates


def trial(binary, root, protocol, rounds):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.num_tickets = 0
    ctx.load_cert_chain(root / "leaf.pem", root / "leaf.key")
    ctx.set_alpn_protocols([protocol])
    count = 1 if protocol == "h2" else 2
    body = response("ok")
    head = (b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nContent-Length: "
            + str(len(body)).encode() + b"\r\n\r\n")
    errors = []

    def serve(listener):
        clients = []
        try:
            for _ in range(count):
                sock, _ = listener.accept()
                sock.settimeout(8)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                c = ctx.wrap_socket(sock, server_side=True)
                clients.append(c)
                assert c.selected_alpn_protocol() == protocol
            if count == 1:
                assert exactly(c, 24) == b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"
                c.sendall(frame(4, 0, 0))
            for _ in range(rounds + 1):
                if count == 1:
                    streams = []
                    while len(streams) < 2:
                        kind, flags, sid, data = receive(c)
                        if kind == 0:
                            assert data == b"{}" and flags & 1
                            streams.append(sid)
                            c.sendall(headers(sid))
                    assert streams[0] != streams[1]
                else:
                    for sock in clients:
                        assert request(sock)[1] == b"{}"
                        sock.sendall(head)
                # Both requests must be in flight before either gets its body.
                time.sleep(.005)
                if count == 1:
                    for sid in reversed(streams):
                        c.sendall(frame(0, 1, sid, body))
                else:
                    for sock in reversed(clients):
                        sock.sendall(body)
        except Exception as exc:
            errors.append(exc)
        finally:
            for sock in clients:
                sock.close()

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(8)
        thread = threading.Thread(target=serve, args=(listener,), daemon=True)
        thread.start()
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        p = subprocess.run([binary, str(listener.getsockname()[1]), root / "ca.der", str(rounds)],
                           capture_output=True, timeout=35)
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        thread.join(10)
        assert not errors and not thread.is_alive() and not p.returncode, (errors, p.stderr)
    elapsed, connections = map(int, p.stdout.split())
    assert connections == count
    cpu = after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime
    return dict(connections=count, pair_ms=elapsed/rounds, total_cpu_ms=round(cpu*1000, 3))


if __name__ == "__main__":
    rng = random.Random(773)
    results = {"h2": [], "http/1.1": []}
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        certificates(root)
        for _ in range(7):
            order = list(results)
            rng.shuffle(order)
            for protocol in order:
                results[protocol].append(trial(sys.argv[1], root, protocol, 40))
    for k, rows in results.items():
        print(k, {key: statistics.median(v[key] for v in rows) for key in rows[0]})
    Path("mux-results.json").write_text(json.dumps(results, indent=2) + "\n")
