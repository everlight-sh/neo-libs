"""Repeatable Linux CPU comparison. Run from the build directory."""

import hashlib
import json
import random
import resource
import statistics
import subprocess
from pathlib import Path


def fixture(count):
    pieces = ["π", ' "hi" ', "one\n", "☕", "hello", " \\ ", "two"] * (1 + count // 7)
    events = [dict(type="response.created", response=dict(id="r"))]
    for part in pieces[:count]:
        events.append(dict(type="response.output_text.delta", delta=part))
    events.append(
        dict(type="response.completed", response=dict(id="r", status="completed"))
    )
    body = "".join(
        "data: "
        + json.dumps(
            {"type": event["type"], "sequence_number": i, **event},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n\n"
        for i, event in enumerate(events)
    )
    return body.encode(), "".join(pieces[:count]).encode()


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def main():
    results = {}
    rng = random.Random(222)
    for count, rounds in [(199, 500), (298, 350), (4096, 25)]:
        data, expected = fixture(count)
        Path(f"{count}.sse").write_bytes(data)
        raw = {k: [] for k in ("neo", "rust", "go")}
        for trial in range(10):
            order = list(raw)
            rng.shuffle(order)
            for lang in order:
                start = cpu()
                p = subprocess.run(
                    ["taskset", "-c", "0", "./" + lang, str(rounds)],
                    input=data,
                    capture_output=True,
                    timeout=60,
                    check=True,
                )
                micros = (cpu() - start) * 1e6 / rounds
                if p.stdout != expected * rounds or p.stderr:
                    raise RuntimeError(
                        (lang, p.stderr[:200], len(p.stdout), len(expected) * rounds)
                    )
                if trial:
                    raw[lang].append(round(micros, 3))
        medians = {k: statistics.median(v) for k, v in raw.items()}
        results[count] = dict(
            rounds=rounds,
            bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            median_cpu_us=medians,
            raw_cpu_us=raw,
        )
        print(count, medians, flush=True)
    Path("results.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
