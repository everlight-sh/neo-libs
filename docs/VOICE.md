# Browser voice and Opus verification

Tested locally with Neo 0.2.22. The browser test uses real WebRTC on macOS
with synthetic signals and muted output. No microphone permission, service
account or external signalling service is needed.

| Participants | PCMU at 8 kHz | Opus at 48 kHz |
|---|---|---|
| Chrome 158 and Firefox 162 | Pass | Pass |
| Safari 27.2 and Firefox 162 | Pass | Pass |
| Safari 27.2 and Chrome 158 | Pass | Pass |

Each browser sends a distinct 440 or 880 Hz tone. The [Neo peer](../tests/voice.neo)
negotiates two independent ICE and DTLS sessions, verifies each fingerprint,
derives distinct SRTP keys, authenticates the incoming RTP, decodes to PCM,
encodes for the other endpoint, encrypts and sends. Both endpoints must receive
at least 80 packets and measure the **other** frequency within 28 Hz, above
−55 dB. The relay must authenticate and send at least 80 packets per direction,
observe over 50 nonquiet frames and report zero rejected audio packets.
Both participants keep sending until the other finishes measuring.

[Cross-browser results](verification-voice/cross.jsonl) list adjacent pairs of
participants. Each Neo counter string gives received, sent, nonquiet and rejected
audio packets for the direction starting at that participant. The
[same-browser pairs](verification-voice/pair.jsonl) and
[single-participant echoes](verification-voice/echo.jsonl) record earlier
checks of the media path before the SRTP steps were moved into the library.

## Running the browser tests

Run from the root with Chrome and Firefox installed. Use a local interface IPv4
address when Firefox refuses loopback ICE candidates. The fixture restricts
media to its own host address. Signalling binds only to 127.0.0.1. Supply
`--exe` or `--other-exe` to locate a browser executable. Safari runs
interactively. Open the local URL printed by the runner in Safari, then click
**Start audio** if required. The runner exits after both codecs finish.

```sh
mkdir -p build
neo build tests/voice.neo --opt-level 3 -o build/voice
addr=$(ipconfig getifaddr en0)
python3 tests/browser_voice.py chrome --other firefox --address "$addr"
python3 tests/browser_voice.py safari --other firefox --address "$addr"
python3 tests/browser_voice.py safari --other chrome
python3 tests/browser_voice.py chrome --pair
python3 tests/browser_voice.py chrome
```

## Embedding the responder

1. Receive authenticated SDP over your application's signalling channel.
   Call `voice_offer(sdp, true)` for Opus or pass false for PCMU. Reject
   invalid offers. Generate a fresh identity, ICE credentials and local SSRC.
   Return the nonempty `voice_answer` with the bound IPv4 address and port.
2. Initialize a controlled ICE agent with the same credentials and local
   candidate, then call `peer_new` as a DTLS server. Supply the offered
   fingerprint. Pump `peer_tick` and `peer_receive` including control replies
   throughout the call. Use only a nominated route.
3. Once `peer_connected` and `dtls_srtp(peer.tls).ok` hold, call `peer_media`
   and `voice_open` once for the SSRC pair. Retain the arena and both contexts.
   Check the returned session's `.ok`. Pass protected audio to `voice_decrypt`
   and send valid frames via `voice_encrypt`. Check each result. For a separate
   reorder queue authenticate SRTP first and pass ordered plaintext RTP to
   `voice_receive`. The matching `voice_send` emits plaintext RTP.
4. PCM is mono signed 16-bit little endian. Use `voice_rate` for the RTP clock.
   Choose a random initial sequence and timestamp, increment sequence per
   packet and timestamp per sample, and wrap at 16 and 32 bits respectively.
   The bridge keeps the remote timestamps because both legs use the same
   clock rate. Close with `peer_close` and release the arena.

## Scope

One sendrecv audio m-line, MID, SSRC, UDP/TLS/RTP/SAVPF, SHA-256 fingerprint,
RTCP multiplexing, passive DTLS, IPv4 and PCMU payload 0 or dynamic Opus
payload 96–127. The Opus SDP mapping is 48000/2 with mono audio by default.
The fixture is a short same-machine call. It terminates encryption at the Neo
bridge and ignores RTCP. It does not provide production signalling, acoustic
processing, device I/O, loss adaptation, renegotiation, video or multi-party
mixing. WAN, NAT traversal, relay integration, mobile browsers, live AI services
and long-duration calls remain unverified. Cryptography is experimental.

## Codec checks

The [x86-64 Linux builds](verification-voice/linux-binaries.json) of both test
executables have no undefined symbols or dynamic library dependencies. All 24
[macOS arm64 checks](verification-voice/mac-vectors.log) passed at 48 kHz.

The [single-stream codec API](../opus/README.md) has independent bidirectional
tests against libopus for 90 combinations of sample rate, channel count and
duration. Each combination checks three packets per direction, sample counts,
nonzero audio and final entropy ranges. Additional tests cover malformed
packet framing, concealment, FEC and silence suppression.

[Linux x86-64 decoder results](verification-voice/vectors.log) cover all
12 [RFC 8251 section 11 vectors](https://www.rfc-editor.org/rfc/rfc8251#section-11)
at five sample rates in mono and stereo. All 120 combinations passed,
including 200,750 per-packet range checks across those runs. The test also
requires the upstream scorer to accept the output against either permitted
reference. Input hashes are checked against the RFC manifest.

Use the [IETF vector archive](https://www.ietf.org/proceedings/98/slides/materials-98-codec-opus-newvectors-00.tar.gz) and the
[Opus 1.5.2 release](https://downloads.xiph.org/releases/opus/opus-1.5.2.tar.gz).
The C compiler below builds only the independent quality scorer. Set
`OPUS_SRC` and `VECTORS` to the extracted source directory and the directory
containing testvector01.bit respectively.

```sh
mkdir -p build
neo build tests/opus.neo --opt-level 3 -o build/opus
OPUS_TEST_BINARY="$PWD/build/opus" python3 -m unittest discover -s tests -p test_opus.py -v
cc -O2 "$OPUS_SRC/src/opus_compare.c" -lm -o build/score
python3 tests/opus_vectors.py build/opus build/score "$VECTORS" --rates 48000 24000 16000 12000 8000
```
