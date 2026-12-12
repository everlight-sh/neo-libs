# Offline Responses stream replay

Median CPU microseconds per response on apteva-test, Linux x86-64, December 12, 2026.
Lower is better. [Samples and input hashes](apteva-test.json) are included.

| Text deltas | Neo 0.2.22 | Go | Rust |
|---:|---:|---:|---:|
| 199 | 156.636 | 181.418 | 38.064 |
| 298 | 232.451 | 275.840 | 55.614 |
| 4,096 | 3,165.680 | 3,668.120 | 750.960 |

The generator creates UTF-8 SSE streams with a response ID, rising sequence
numbers, escaped text, newlines and a completion record. There are no live
requests or private recordings. Each executable reads the same bytes from
stdin, replays the stream repeatedly, checks the response ID, sequence and
completion, then writes the decoded text for every repetition. The driver
compares every output byte with the expected text and rejects stderr.

Neo uses the package's full Responses decoder and standard SSE parser, with
4 KiB input chunks and a reusable output buffer. Go and Rust use line readers
and typed JSON decoders for this fixture's single-line data events. They cover
a narrower protocol subset. Rust is fastest here. This measures a particular
parser workload and excludes TLS, provider inference, tool calls and UI latency.

Run on Linux with Neo, Go, Cargo, Python 3 and taskset available, from the repository root.

```sh
sh bench/stream/build.sh
cd build/stream
python3 ../../bench/stream/bench.py
```

The driver pins each child to CPU 0, shuffles the order with a fixed seed,
warms up once and measures nine batches. The 199, 298 and 4,096 delta batches
contain 500, 350 and 25 responses respectively. CPU includes user and system
time of child processes, including amortized startup and output. The driver
writes results.json and the three generated fixtures in the build directory.
