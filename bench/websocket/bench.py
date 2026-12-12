"""Run from the binaries directory, inside a private two-CPU Linux network namespace."""

import argparse
import json
import os
import random
import socket
import statistics
import subprocess
import time
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--samples", type=int, default=7)
p.add_argument("--ms", type=int, default=2000)
args = p.parse_args()
rng = random.Random(222)
langs = ["neo", "go", "rust", "zig"]
env = dict(os.environ, NEO_THREADS="1", GOMAXPROCS="1")


def sample(lang, c, size):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    server = subprocess.Popen(["taskset", "-c", "0", "./" + lang, port], env=env)
    try:
        time.sleep(0.10)
        assert server.poll() is None
        return float(
            subprocess.check_output(
                ["taskset", "-c", "1", "./load", port, str(c), str(size), str(args.ms)],
                env=env,
                timeout=args.ms / 1000 + 12,
            )
        )
    finally:
        server.terminate()
        try:
            server.wait(2)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


rows = {}
for c in [1, 16]:
    for size in [64, 4096]:
        raw = {l: [] for l in langs}
        for trial in range(args.samples):
            order = langs.copy()
            rng.shuffle(order)
            for lang in order:
                x = sample(lang, c, size)
                assert 0 < x < float("inf")
                raw[lang].append(x)
        med = {l: statistics.median(v) for l, v in raw.items()}
        print(c, size, med, flush=True)
        rows[f"{c}x{size}"] = {"median": med, "raw": raw}
        Path("ws.json").write_text(
            json.dumps({"ms": args.ms, "rows": rows}, indent=2) + "\n"
        )
