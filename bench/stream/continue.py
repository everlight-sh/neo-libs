"""Run with the continuation helper built at --opt-level 3. Counts CPU for the native child only."""
import json, random, resource, statistics, subprocess, sys
from pathlib import Path


def cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime


def run(binary):
    rng = random.Random(9493)
    output = {}
    for count, rounds in [(10, 100), (100, 100), (1000, 100), (10000, 50)]:
        data = [{"key": i, "value": "q" * 72} for i in range(count)]
        encode = lambda v: json.dumps(v, separators=(",", ":")).encode()
        raw = encode(data)
        expected = encode(data + [{"kind": "new"}] * rounds)
        samples = {"rebuild": [], "join": []}
        for rep in range(6):
            order = list(samples)
            rng.shuffle(order)
            for name in order:
                t = cpu()
                p = subprocess.run([binary, str(rounds), str(int(name == "rebuild"))],
                                   input=raw, capture_output=True, check=True, timeout=60)
                used = (cpu() - t) * 1e6 / rounds
                assert p.stdout == expected and not p.stderr
                if rep:
                    samples[name].append(round(used, 3))
        medians = {k: statistics.median(v) for k, v in samples.items()}
        output[count] = dict(input_bytes=len(raw), rounds=rounds, raw_cpu_us=samples,
                             median_cpu_us=medians)
        print(count, medians, flush=True)
    Path("continuation-results.json").write_text(json.dumps(output, indent=2) + "\n")


if __name__ == "__main__":
    run(sys.argv[1])
