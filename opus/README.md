# neo-opus

A stateful, fixed-point single-stream Opus encoder and decoder in Neo.
Supports SILK, hybrid and CELT, mono and stereo, 8, 12, 16, 24 and 48 kHz,
and 2.5, 5, 10, 20, 40, 60, 80, 100 and 120 ms packets. PCM is interleaved
signed 16-bit little endian. Frame lengths count samples **per channel**.
Use the separate `opus-packet` package for packet inspection alone.

## Using the codec

Add `opus={path="../opus",version="0.1.0"}` under `[dependencies]` for a
sibling checkout and run `neo pkg lock`. An example round trip follows.

```neo
import "pkg:opus" as op
import "std:arena"
effect(fs,net,process) fn main()->i64
  = using arena=new_arena(8) in
    using enc=op::opus_encoder(arena,48000,1,2048) in
    using dec=op::opus_decoder(arena,48000,1) in
    let ok=op::opus_settings(enc,32000,5,true,false,0,false) in check ok in
    let silence=arr(i in 0..1920) u8(0) in
    let packet=op::opus_encode(enc,silence,1200) in check packet.ok in
    let pcm=op::opus_decode(dec,packet.value,5760,false) in check pcm.ok in len(pcm.value)
```

- Keep one handle per direction and stream. Check `opus_ready` after construction.
  Serialize access and keep the arena alive. Each direction uses a 768 KiB
  buffer including scratch space, tables and codec state.
- Applications are 2048 for voice, 2049 for audio and 2051 for restricted low delay.
  `opus_settings` sets bitrate (500–512000 bit/s), complexity (0–10), VBR,
  in-band FEC, estimated packet loss (0–100 percent) and DTX.
- `opus_encode` takes one PCM frame and an output byte limit of 1–1276.
  `opus_decode` takes one packet (at most 65535 bytes), a sample limit of
  at most 120 ms and a flag for decoding in-band FEC. For packet loss
  concealment pass an empty packet and the exact missing duration. For FEC,
  decode the following packet first with the flag set and the missing frame
  length, then normally for its own audio. The decoder can fall back to
  concealment when redundant data is absent.
- Check the returned `.ok` before using `.value`. `opus_range` returns the last
  entropy coder checksum. `opus_reset` clears stream history.
- Scope excludes Ogg, multistream surround, projection, floating-point PCM,
  neural enhancements, DRED and arbitrary control requests.

## Source and verification

The checked-in [Neo source](src/lib.neo) is a mechanical translation of
[Xiph Opus 1.5.2](https://downloads.xiph.org/releases/opus/opus-1.5.2.tar.gz).
Retain [COPYING](COPYING) and the [source notices](NOTICE).
Normal application builds use only Neo. There is no linked native codec,
bytecode interpreter or runtime dependency on the translation tools.

The maintainer-only [generator](../tools/opus/regen.py) verifies the upstream
archive and compiles the integer implementation to a temporary wasm32
intermediate with no imports. It converts 300 functions to Neo, with direct
calls, loops over basic blocks and bounded buffer accesses. It emits no
wasm file in the package. The generated control flow is bulky and more
expensive to compile than the small fixed speech codec in `audio`.

From the repository root, use Python 3.12+, LLVM and LLD 21.1.8 and the Zig
0.16.0 libc header tree. Override `LLVM_BIN`, `WASM_LD` and `ZIG_INCLUDE`
if installed outside Homebrew on Apple Silicon. The last variable points
to the directory containing wasm-wasi-musl and generic-musl.

```sh
python3 tools/opus/regen.py /path/to/opus-1.5.2.tar.gz
```

Default mode checks byte equality. Edit the templates in `tools/opus` and use
`--write` for intentional updates. Review changes, regenerate dependent locks
and rerun [codec and browser verification](../docs/VOICE.md).
