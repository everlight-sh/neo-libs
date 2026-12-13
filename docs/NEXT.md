# neo-libs profiles

Use Neo 0.2.22 for the ownership fix when passing
records and derived fields to one call. Run `neo pkg verify` at the root.

## Audio and realtime

All PCM below is signed little-endian 16-bit. The codecs are pure Neo.
External decoders run only in the tests.

- [`opus`](../opus/README.md) handles single-stream SILK, hybrid and CELT,
  including mono, stereo, loss concealment and in-band FEC. Use it for
  browser audio. The older fixed speech profile remains in `audio`.
- `opus_nb_new` creates a state for **one** direction. Thread its
  replacement through `opus_nb_encode` or `opus_nb_decode`. Each packet
  represents 80 mono samples at 8 kHz. This fixed unvoiced SILK profile
  trades bitrate for simplicity. Its decoder accepts the encoder's canonical
  packets only. Arbitrary voice-service Opus, CELT, FEC and PLC are outside
  the profile. See [the libopus comparison](../tests/test_opus_nb.py).
- [MP3 encoding and decoding](MP3.md) support mono and stereo at nine
  sample rates with CBR and VBR, including incremental reads and writes.
- The legacy `mp3_encode_mono48` takes 1–128 blocks of 1,152 mono samples at 48 kHz.
  It adds one padding frame at each end. `mp3_decode_mono48` preserves
  those frames. This MPEG-1 Layer III subset uses 160 kb/s, long windows,
  16 subbands and no bit reservoir or tags. It cannot play arbitrary MP3
  files. See [the FFmpeg comparison](../tests/test_mp3.py).
- `realtime_audio_new` bounds both queues. Check admission from
  `realtime_capture` and `realtime_play`. Call `realtime_tick` with a
  monotonic clock and send the returned events. `realtime_interrupt`
  generates cancellation and truncation. After `realtime_reconnect`,
  associate incoming frames with their original generation to reject
  stale audio. The host owns devices, scheduling and service connections.

## WebRTC

`peer_new` needs a configured ICE agent, identity, client/server role,
fresh entropy and a fingerprint from authenticated signalling.
Drive `peer_tick` and `peer_receive` for one UDP component. Forward their
outgoing packets on the selected route. After `peer_connected`, use
`peer_media` once per SSRC pair and retain both contexts to preserve replay
and packet-index state. Authenticate protected media before use.
[The peer test](../tests/peer.neo) covers nomination, fingerprint failure,
media and replay between two Neo endpoints.

The DTLS client can call `channel_start` with a random nonzero verification tag,
initial TSN, UTF-8 label and time in milliseconds. Use `peer_send` for SCTP
packets and pass decrypted application data into `channel_receive`.
Drive retries with `channel_tick`. One reliable ordered DCEP channel opens
on stream zero. Wait for `channel_ready` before each `channel_send`.
Only one message can be outstanding, with 1–1,000 bytes per message.
Fragmentation, channel reset, graceful SCTP shutdown, passive opening and
multiple streams are outside this subset. The Pion check covers SCTP and
DCEP over framed pipes separately from DTLS. Browser data channels remain
unverified. [The browser voice tests](VOICE.md) cover two-way PCMU and Opus
media between Chrome, Firefox and Safari on one host.

## Provider and tool transports

- Use `provider_h2_start` for Responses, Messages or chat completions
  after negotiating h2. The caller pumps the `std:http2` connection, sends
  pending bytes and routes events to `provider_h2_feed` for the matching
  stream. See [the basic driver](../tests/provider_h2.neo) and the
  [multiplexed TLS example](../tests/provider_h2_tls.neo), which checks
  ALPN before sending two requests and routes out-of-order replies. The existing
  HTTP/1.1 driver does not automatically upgrade or replay requests.
- Use `mcp_pipeline` for up to 32 stdio requests within the 4 KiB write
  limit. Correlate replies by ID. `mcp_http_resume` uses Last-Event-ID
  for an interrupted response and `mcp_http_bearer` updates HTTPS credentials.
  Token acquisition, storage and retry policy belong to the caller.
- The WebSocket deflate codec requires both sides to agree to no context
  takeover. Use `websocket_deflate_offer`, validate the negotiation, then
  use `websocket_deflate_new` and `websocket_deflate_encode`. The hub
  remains plain TCP.

See [PostgreSQL](../postgres/README.md), [SQLite](../sqlite/README.md),
[Redis](../redis/README.md) and [OAuth](../oauth2/README.md) for the
database and authentication profiles.

## Verification

Run from the repository root with Neo 0.2.22 on PATH.
The Go peer is optional and needs the modules pinned in its directory.

```sh
mkdir -p build
(cd tests/peers/channel && go build -mod=readonly -o ../../../build/channel-peer .)
NEO_CHANNEL_PEER="$PWD/build/channel-peer" python3 -m unittest discover -s tests -v
python3 tests/readiness.py
neo build tests/messages_bench.neo -o build/messages-bench
time build/messages-bench
# macOS only
python3 tests/profile_agent_macos.py
```

The benchmark processes ten streams of 10,000 text deltas each. It isolates
the Messages decoder and excludes networking, TLS and provider latency.
The memory probe prints process-tree peak RSS, the program's peak memory
footprint and RSS samples from the Python MCP child. They are distinct metrics.
