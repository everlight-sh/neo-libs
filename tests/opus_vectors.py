"""Run RFC 8251 section 11 vectors with the upstream opus_compare test scorer."""

import argparse
import hashlib
import struct
import subprocess as sp
import tempfile
import time
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("binary", type=Path)
p.add_argument("scorer", type=Path)
p.add_argument("directory", type=Path)
p.add_argument("--rates", type=int, nargs="+", default=[48000])
args = p.parse_args()
# Check every input against the hashes published in RFC 8251 section 11.
hashes = Path(__file__).with_suffix(".sha1").read_text().splitlines()
if len(hashes) != 36:
    raise SystemExit("Incomplete RFC 8251 manifest")
for line in hashes:
    expected, name = line.split()
    if hashlib.sha1((args.directory / name).read_bytes()).hexdigest() != expected:
        raise SystemExit(f"Wrong RFC 8251 input: {name}")
errors = []
for rate in args.rates:
    for channels in [2, 1]:
        for idx in range(1, 13):
            prefix = args.directory / f"testvector{idx:02}"
            wire = prefix.with_suffix(".bit").read_bytes()
            offset = 0
            packets = 0
            while offset < len(wire):
                offset += 8 + struct.unpack_from(">I", wire, offset)[0]
                packets += 1
            assert offset == len(wire)
            start = time.monotonic()
            run = sp.run(
                [args.binary.resolve(), "check", str(rate), str(channels)],
                input=wire,
                capture_output=True,
                check=False,
                timeout=180,
            )
            seconds = time.monotonic() - start
            label = (
                f"{rate} Hz {channels}ch {prefix.name} {packets} packets {seconds:.3f}s"
            )
            if run.returncode or run.stderr or not run.stdout:
                print(label, "FAIL", run.returncode, run.stderr[:160], flush=True)
                errors.append(label)
                continue
            with tempfile.NamedTemporaryFile() as output:
                output.write(run.stdout)
                output.flush()
                for suffix in [".dec", "m.dec"]:
                    check = sp.run(
                        [
                            args.scorer.resolve(),
                            *(["-s"] if channels == 2 else []),
                            "-r",
                            str(rate),
                            str(prefix) + suffix,
                            output.name,
                        ],
                        capture_output=True,
                        check=False,
                        text=True,
                    )
                    if check.returncode == 0:
                        break
                print(
                    label,
                    "PASS" if check.returncode == 0 else "FAIL",
                    (check.stdout + check.stderr).strip().splitlines()[-1],
                    flush=True,
                )
                if check.returncode:
                    errors.append(label)
if errors:
    raise SystemExit(f"Failures: {errors}")
