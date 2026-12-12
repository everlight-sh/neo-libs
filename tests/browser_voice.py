"""Exercise a Neo DTLS/SRTP peer with a real browser on loopback only."""

import argparse
import contextlib
import http.server
import json
import os
import secrets
import signal
import subprocess
import tempfile
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("browser", choices=["chrome", "firefox", "safari"])
parser.add_argument("--binary", default="build/voice")
parser.add_argument("--exe")
parser.add_argument(
    "--pair", action="store_true", help="bridge two independent PeerConnections"
)
parser.add_argument(
    "--address", default="127.0.0.1", help="local IPv4 for same-host ICE"
)
parser.add_argument(
    "--other",
    choices=["chrome", "firefox", "safari"],
    help="run each side in a different browser",
)
parser.add_argument("--other-exe")
args = parser.parse_args()
if args.other:
    args.pair = True
token = "/" + secrets.token_urlsafe(20) + "/"
results = []
children = []
page = Path(__file__).with_name("voice.html").read_bytes()
pending = {}
replies = {}
width = 2 if args.pair else 1


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 1  # Ignore speculative browser connections that send no request.

    def log_message(self, *a):
        pass

    def reply(self, body, mime="text/plain"):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] != token:
            return self.send_error(404)
        self.reply(page, "text/html")

    def do_POST(self):
        if not self.path.startswith(token) or self.headers.get("Origin") != origin:
            return self.send_error(403)
        size = int(self.headers.get("Content-Length", "0"))
        if size < 1 or size > 65536 * width:
            return self.send_error(400)
        data = self.rfile.read(size)
        op = self.path[len(token) :]
        if args.other and op.startswith(("cross/", "poll/")):
            kind, action, codec, side = op.split("/")
            if (
                side not in ("0", "1")
                or codec not in ("pcmu", "opus")
                or action not in ("offer", "ready", "result")
            ):
                return self.send_error(400)
            key = action + "/" + codec
            i = int(side)
            if kind == "cross":
                pair = pending.setdefault(key, [None, None])
                if pair[i] is not None:
                    return self.send_error(400)
                pair[i] = data
                if all(pair):
                    if action == "offer":
                        replies[key] = self.answer(codec, pair)
                    else:
                        if action == "result":
                            self.record([json.loads(r) for r in pair])
                        replies[key] = [b"ok", b"ok"]
            if key not in replies:
                return self.reply(b"waiting")
            return self.reply(replies[key][i])
        if op in ("offer/pcmu", "offer/opus") and len(children) < 2:
            offers = data.split(b"\0")
            if len(offers) != width or any(not 0 < len(sdp) <= 65536 for sdp in offers):
                return self.send_error(400)
            self.reply(b"\0".join(self.answer(op.split("/")[1], offers)))
        elif op == "result":
            self.record(json.loads(data))
            self.reply(b"ok")
        else:
            self.send_error(400)

    def answer(self, codec, offers):
        data = b"\0".join(offers)
        proc = subprocess.Popen(
            [args.binary, str(int(time.time())), codec, args.address],
            stdin=-1,
            stdout=-1,
        )
        children.append(proc)
        proc.stdin.write(data)
        proc.stdin.close()
        answers = []
        for _ in offers:
            lines = []
            while True:
                line = proc.stdout.readline()
                if not line.strip():
                    break
                lines.append(line)
            answers.append(b"".join(lines))
        return answers

    def record(self, group):
        if len(children) > len(results):
            child = children[-1]
            child.wait(timeout=20)
            lines = child.stdout.read().decode().strip().splitlines()
            for result, line in zip(group, lines):
                result["neo"] = line
            if child.returncode:
                raise RuntimeError(f"Neo exited with {child.returncode}")
        results.append(group)
        for result in group:
            print(json.dumps(result), flush=True)


def validate(result, codec, side):
    expected = [880, 440][side] if args.pair else 523.25
    assert result["codec"] == codec and "error" not in result, result
    assert (
        result["received"] >= 80
        and result["peak"] > -55
        and abs(result["frequency"] - expected) < 28
    ), result
    if result.get("media"):
        assert result["media"].lower() == "audio/" + codec
    media, rx, tx, audible, bad = result["neo"].split()
    assert (
        media == "media"
        and int(rx) >= 80
        and int(tx) >= 80
        and int(audible) > 50
        and int(bad) == 0
    ), result


def launch(name, exe, url, profile):
    if name == "safari":
        print("Open in Safari and press Start audio if needed", url, flush=True)
    else:
        if name == "chrome":
            cmd = [
                exe or "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "--headless",
                "--disable-background-networking",
                "--no-first-run",
                "--user-data-dir=" + profile,
                "--autoplay-policy=no-user-gesture-required",
                url,
            ]
        else:
            Path(profile, "user.js").write_text(
                'user_pref("media.autoplay.default",0);\nuser_pref("media.peerconnection.ice.loopback",true);\nuser_pref("media.peerconnection.ice.no_host",false);\n'
            )
            cmd = [
                exe or "firefox",
                "--headless",
                "--no-remote",
                "--profile",
                profile,
                url,
            ]
        return subprocess.Popen(cmd, start_new_session=True, stdout=-3, stderr=-3)


with (
    contextlib.ExitStack() as stack,
    http.server.HTTPServer(("127.0.0.1", 0), Handler) as server,
):
    server.timeout = 1
    origin = f"http://127.0.0.1:{server.server_port}"
    url = origin + token
    browsers = []
    try:
        for i, (name, exe) in enumerate(
            [(args.browser, args.exe), (args.other, args.other_exe)]
        ):
            if not name:
                continue
            query = f"?side={i}" if args.other else ("?pair" if args.pair else "")
            proc = launch(
                name,
                exe,
                url + query,
                stack.enter_context(tempfile.TemporaryDirectory()),
            )
            if proc:
                browsers.append(proc)
        until = time.monotonic() + 70
        while len(results) < 2 and time.monotonic() < until:
            server.handle_request()
            if any(b.poll() is not None for b in browsers) and len(results) < 2:
                raise RuntimeError("browser exited early")
        if args.other and len(results) == 2:
            # Give the first participant time to collect the final acknowledgement.
            server.timeout = 0.25
            server.handle_request()
        assert len(results) == 2, results
        for group, codec in zip(results, ["pcmu", "opus"]):
            assert len(group) == width
            for side, result in enumerate(group):
                validate(result, codec, side)
    finally:
        for proc in children:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        for browser in browsers:
            if browser.poll() is not None:
                continue
            os.killpg(browser.pid, signal.SIGTERM)
            try:
                browser.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(browser.pid, signal.SIGKILL)
                browser.wait()
