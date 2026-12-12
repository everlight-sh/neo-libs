# Offline Responses stream replay

Median CPU microseconds per response on apteva-test, Linux x86-64, December 12, 2026.
Lower is better. The speed ratio divides the Rust median by the Neo batch median.

| Text deltas | Neo v0.6.0 decoder | Neo batch | Rust | Go | Rust CPU / Neo batch CPU |
|---:|---:|---:|---:|---:|---:|
| 199 | 160.302 | 16.034 | 37.252 | 177.026 | 2.32× |
| 298 | 237.789 | 20.583 | 53.806 | 259.891 | 2.61× |
| 4,096 | 3,248.120 | 238.400 | 739.440 | 3,569.360 | 3.10× |

The [baseline rerun](apteva-baseline.json) used the original neo-libs v0.6.0
reader. The [batch run](apteva-batch.json) uses the new provider API on Neo
0.2.22. The SHA-256 hashes of the three inputs match the [original
measurements](apteva-test.json). The Go and Rust programs are unchanged.

## Extra metadata experiment

A second fixture adds item IDs, output and content indexes, empty logprobs,
and changing obfuscation strings. A seeded generator shuffles the JSON field
order on every text event and uses spaced JSON. [Raw samples](apteva-metadata.json)
include the hashes of these larger inputs.

| Text deltas | Neo batch | Rust | Go | Rust CPU / Neo batch CPU |
|---:|---:|---:|---:|---:|
| 199 | 32.152 | 77.414 | 356.916 | 2.41× |
| 298 | 46.334 | 119.903 | 558.754 | 2.59× |
| 4,096 | 954.640 | 1,844.280 | 7,389.000 | 1.93× |

The longest metadata stream falls short of a 2× speedup. Other workloads,
especially large individual text strings and tool-heavy responses, may spend
more time in the general decoder.

## What this measures

The generator creates UTF-8 SSE streams with a response ID, rising sequence
numbers, escaped text, newlines and a completion record. There are no live
requests or private recordings. Each executable reads the same bytes from
stdin, replays the stream repeatedly, checks the response ID, sequence and
completion, then writes the decoded text for every repetition. The driver
compares every output byte with the expected text and rejects stderr.

Neo feeds 4 KiB chunks into [responses_feed](../../docs/STREAMING.md)
and writes to a reusable output buffer. This opt-in API combines adjacent
short text events within the current read. It validates compact fields
directly and falls back to the existing SSE and JSON implementations for
other records. The original API exposes individual events. Go and Rust use
line readers and typed JSON decoders for this fixture's single-line data events.
The comparison covers final text assembly. It excludes network I/O, inference,
tool calls, display latency and the cost of a callback per original delta.

## Reproduce

Run on Linux with Neo, Go, Cargo, Python 3 and taskset available, from the repository root.

```sh
sh bench/stream/build.sh
cd build/stream
python3 ../../bench/stream/bench.py
python3 ../../bench/stream/bench.py --metadata
```

The driver pins each child to CPU 0, shuffles the order with a fixed seed,
warms up once and measures nine batches. The 199, 298 and 4,096 delta batches
contain 500, 350 and 25 responses respectively. CPU includes user and system
time of child processes, including amortized startup and output. The driver
writes results.json and metadata-results.json alongside the generated
fixtures in the build directory.

## Array updates and concurrent TLS requests

From the repository root, with Neo 0.2.24 on PATH and OpenSSL 3 available
for the test certificates, run the following in a fresh output directory.

```sh
root=$PWD
mkdir -p build/stream
neo build bench/stream/continue.neo --opt-level 3 -o build/stream/continue
neo build bench/stream/mux.neo --opt-level 3 -o build/stream/mux
cd build/stream
python3 "$root/bench/stream/continue.py" ./continue
python3 "$root/bench/stream/mux.py" ./mux
```

The continuation test checks every output byte. It compares a rebuild from
decoded children with the bounded join. Five runs per size follow a warm-up.
CPU per append includes initial parsing, final output and process launch
amortized over the measured batch. Each method still builds a full array.

The multiplexing test compares one HTTP/2 connection with two persistent
HTTP/1.1 connections. Both POSTs must be in flight before a local TLS
test peer responds. It waits 5 ms, then delivers both bodies in reverse
order. Each of seven interleaved runs uses one warm-up pair and 40 timed
pairs. Pair latency excludes setup. Child CPU includes launch, TLS and
warm-up. The Python server's CPU is excluded. No remote provider is used.
