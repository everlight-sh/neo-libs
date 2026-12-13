# MP3 performance on apteva-test

December 13, 2026 · Linux x86-64 · AMD EPYC Genoa · Neo 0.2.24 · Go 1.25.14

Median CPU milliseconds for a six-second input. Lower is faster. Each
program ran on CPU 0 with one warm-up and nine measured trials shuffled
within each group. The [raw measurements](apteva-test.json) include
wall time, process CPU, peak memory, output hashes and quality checks.

| Input | Neo encode | Go + LAME | Neo decode | go-mp3 | Go + mpg123 |
|---|---:|---:|---:|---:|---:|
| 48 kHz stereo 128 kb/s | 35.88 | 79.52 | 37.82 | 81.82 | 7.66 |
| 44.1 kHz stereo 192 kb/s | 39.95 | 71.84 | 37.36 | 85.17 | 9.05 |
| 48 kHz mono 64 kb/s | 17.82 | 40.15 | 19.06 | 42.68 | 5.24 |
| 44.1 kHz stereo VBR | 34.15 | 48.49 | 36.50 | 78.49 | 7.64 |

Go used purego v0.11.1 with the system LAME 3.100 shared library for
encoding. The pure-Go decoder was go-mp3 v0.3.4. The last column used
purego with the system mpg123 1.32.10 decoder. Neo was statically linked
with zero undefined symbols. Native mpg123 was the fastest decoder in
every case.

Median peak RSS measured separately with GNU time across five runs per
case ranged from 688 to 704 KiB for Neo encoding and 1,416 to 1,800 KiB
for Neo decoding. Go with LAME used 6,732 to 6,780 KiB. The go-mp3 process
used 8,880 to 10,416 KiB and Go with mpg123 used 6,356 to 6,508 KiB. Linux
high-water marks are coarse at these sizes and include runtime overhead.

## Workload and quality

All runs include process startup, codec setup, streaming file reads and
output. Input consists of deterministic sweeps, noise, silence and impulses.
The Go program uses GOMAXPROCS=1. It hides input seeking to avoid a
pre-scan by go-mp3 and extracts one channel for mono, since that library
always emits stereo. All decoders read identical LAME bytes per case.
Neo's maximum absolute difference from mpg123 was one PCM16 unit. The
go-mp3 maximum was two. Every trial reproduced its warm-up output.

| Input | Neo bytes | LAME bytes | Neo SNR | LAME SNR |
|---|---:|---:|---:|---:|
| 48 kHz stereo 128 kb/s | 96,384 | 96,384 | 23.91 dB | 20.16 dB |
| 44.1 kHz stereo 192 kb/s | 144,822 | 144,822 | 27.56 dB | 25.58 dB |
| 48 kHz mono 64 kb/s | 48,192 | 48,192 | 26.14 dB | 21.15 dB |
| 44.1 kHz stereo VBR | 116,349 | 114,754 | 26.22 dB | 22.03 dB |

The harness uses raw frame streams. It decodes both outputs with mpg123,
aligns by the respective delays of 1,152 and 1,105 samples, then measures
signal-to-noise ratio over the original input length. SNR measures waveform
error. It cannot establish perceived quality. Neo uses a simpler encoder
with long windows and independent channels. VBR compares Neo's nominal
128 kb/s setting to LAME V4. The two encoders make different bitrate
choices and Neo produced 1.39% more bytes in that case.

## Reproduction

Use an idle Linux x86-64 host with CPU 0 available, Neo 0.2.24, Go,
Python 3, GNU time, libmp3lame.so.0 and libmpg123.so.0. FFmpeg is needed
for the separate matrix check. From the neo-libs root run the following
in a shell. The harness writes generated files in a fresh scratch directory.

```sh
root="$PWD"
out="$(mktemp -d)"
neo pkg verify
neo build tests/mp3_stream.neo --opt-level 3 -o "$out/neo-codec" --report >"$out/build.json"
(cd bench/mp3 && CGO_ENABLED=0 go build -mod=readonly -o "$out/go-codec" .)
cd "$out"
python3 "$root/bench/mp3/run.py"
python3 "$root/bench/mp3/matrix.py"
```

The [matrix](matrix.py) checks all 504 combinations of nine sample
rates, two channel layouts, 14 bitrate settings and two bitrate modes.
On the test host, FFmpeg and Neo decoded all streams with equal lengths
and maximum absolute difference of one PCM16 unit. This checks format
interoperability. It gives no quality floor at very low bitrates.

See the [codec profile and API](../../docs/MP3.md) for limitations.
