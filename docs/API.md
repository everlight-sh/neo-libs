# API and supported profiles

Import packages through a reviewed `neo.lock`, for example
`import "pkg:websocket" as ws`. Package manifests use exact versions and local
source paths. `neo pkg vendor` makes a consumer independent of those original
source paths.

## Ownership and transport

Callers retain scoped socket, TLS-session, cancellation and process owners in
an Arena. Typed transport captures carry generational `Ref<T>` values; stale
owners fail closed. Deadlines are absolute monotonic milliseconds. Resource
cleanup is checked with native before/after live-resource counts.

`HttpIO<C>` has typed `read(context, deadline)` and
`write(context, bytes, deadline)` callbacks. Standard adapters
`http_plain_transport` and `http_tls_transport` use actual TCP/TLS I/O. Callback
errors propagate; a successful short write is still an error. The bounded
connection pool does not own or silently retry side-effecting requests.

## MCP and provider streaming

See [reusable TLS sessions, early tool hints and the native stdio server](STREAMING.md).

`mcp_process_transport`, `mcp_new`, `mcp_initialize`, `mcp_tools_list`, and
`mcp_tools_call` implement sequential stdio RPC. Each operation returns its
updated client state and an explicit success/error result. JSON null is a valid
successful result. `mcp_take_notifications` drains retained notifications.
Remote error objects are retained separately from transport errors.

Over HTTP (Streamable HTTP, revisions 2025-06-18 and 2025-03-26) the same
calls are `mcp_http_new(url,roots,headers)`, `mcp_http_initialize`,
`mcp_http_tools_list`, `mcp_http_tools_call`, `mcp_http_request`,
`mcp_http_notify`, `mcp_http_take_notifications` and `mcp_http_close`; each takes
the arena that owns the connection. Each new request uses POST. The answer is
read as JSON or as an event stream, up to the response. The session id and the
negotiated protocol version go with every later message, and `mcp_http_close`
ends the session with DELETE. A ping the server sends inside a stream is
answered on a second connection; other server requests get "Method not
supported". `error.code` 2 means the server no longer knows the session
(initialize again) and 13 that it wants credentials, which go in `headers`.
The connection is kept between messages and replaced after 10 s idle, after a
stream the server leaves open, or when the server closes it; a request is
never sent twice. Use `mcp_http_resume` for GET with Last-Event-ID after an
incomplete response and `mcp_http_bearer` to replace HTTPS credentials.
There is no unsolicited GET stream or automatic token acquisition.
See [new profiles](NEXT.md) for pipelines, media, WebRTC and HTTP/2.

MCP frames are newline-delimited and bounded to 1 MiB. At most 64 notifications
can be retained and 256 interleaved messages processed for one response. Stderr
is drained during both blocked reads and writes. Initialization negotiates the
implemented 2025-06-18, 2025-03-26 or 2024-11-05 profiles. This does not implement
all optional MCP server capabilities.

The `providers` package normalizes Responses SSE events and builds requests,
tool outputs and continuations. Tool arguments must finish and validate before
execution; a completed response is required before a tool is marked ready.
Opaque completed items, including encrypted reasoning, survive continuation.
Limits: 32 calls, 128 KiB arguments per call, 1 MiB accumulated text. Stream
sequence and response identity checks reject corrupt/inconsistent input.
Two more decoders produce the same events (`created`, `text`, `thinking`,
`tool_start`, `tool_delta`, `item_done`, `tool_ready`, `completed`):

- Anthropic Messages: `messages_new`, `messages_event`, `messages_request(model,
  max_tokens, system, messages, tools, options)`, `messages_headers(key)`,
  `messages_assistant`, `messages_tool_result(id, output, failed)`,
  `messages_continue(messages, state, results)`, `messages_stop_reason`. Every
  finished content block is kept as sent, thinking blocks with their signatures
  and redacted thinking included, so the assistant turn goes back unchanged.
  `completed` carries the stop reason; tools are marked ready only after
  `tool_use`, never after `max_tokens` or `refusal`. Tool input is parsed
  strictly and must be an object; validate it against the tool's schema before
  running the tool. Limits: 64 blocks, 32 calls, 1 MiB input per call, 1 MiB
  text and thinking.
- Chat completions (OpenAI and compatible servers): `chat_new`, `chat_event`,
  `chat_request(model, messages, tools, options)`, `chat_headers(key)`,
  `chat_assistant`, `chat_tool_result`, `chat_continue`, `chat_finish_reason`.
  The stream must end with `[DONE]`; tools are marked ready only then, and not
  after `length` or `content_filter`. Only the first choice is read.

`provider_http_start(io, provider, host, path, body, headers, deadline)` and
`provider_http_read` drive any of the three (1 Responses, 2 Messages, 3 chat)
over a caller-owned transport; a stream that ends early is an error. The
older `responses_http_*` calls remain.

To send several requests on one connection, start each with
`provider_http_start_keepalive` (or `responses_http_start_keepalive`). When a
stream is done, `provider_http_finish(state, deadline)` reads the answer to
its end and `provider_http_reusable(state)` says whether the same transport
can carry the next request; when it is false, close it and connect again.
Reuse saves the name lookup, the TCP connect and the TLS handshake of every
request after the first.

A refusal (a status other than 200, or a 200 that is not an event stream) is
an error whose code is the status and whose message ends with the first
4 KiB of the answer's body, where a provider says why.

`tests/provider_bench.neo` measures the driver against a local peer; with a
Go client doing the same work (net/http, a line scanner, encoding/json) on a
two-core x86-64 machine, a request of 200 text chunks cost 265 µs of CPU in
Neo and 515 µs in Go on a kept connection, with a peak of 0.6 MiB against
12 MiB.

`tests/agent_path.neo` demonstrates HTTPS stream → real subprocess MCP tool →
continuation → final answer → atomic state snapshot against independent local
peers. It makes no paid/live model request.

## WebSocket

`websocket_new`, `websocket_feed`, `websocket_encode`, `websocket_request`,
`websocket_upgrade_valid` and `websocket_eof` are pure framing/handshake helpers.
The live client uses:

- `websocket_connect_io(io, host, path, headers, limit, deadline)`
- `websocket_send_io(state, opcode, payload, deadline)`
- `websocket_next_io(state, deadline)`

The server side: `websocket_request_parse` and `websocket_response` are the
pure handshake (`websocket_offered` tests an offered subprotocol,
`websocket_refusal` builds a 400/403/404/426/503 answer). Over a transport:

- `websocket_offer_io(io, deadline)` reads the upgrade request (path, host,
  origin, offered subprotocols)
- `websocket_accept_io(io, offer, protocol, headers, limit, deadline)` answers
  101 and returns the same live state as the client side; server frames go out
  unmasked and client frames must arrive masked
- `websocket_refuse_io(io, status, deadline)`

Many clients on one plain TCP listener, from one task:

- `websocket_hub(capacity, limit)`, `websocket_hub_patience`, `websocket_hub_backlog`
- `websocket_hub_turn(arena, listener, hub, deadline, cancellation)` waits for
  readiness, accepts, reads, answers handshakes, pings and closes, writes what
  is queued, and returns events: 1 opened (payload is the path), 2 message,
  3 closed (opcode is the close code; 1006 when the connection just ended)
- `websocket_hub_send(hub, id, opcode, payload)`, `websocket_hub_broadcast`,
  `websocket_hub_close(hub, id, code)`, `websocket_hub_shutdown`,
  `websocket_hub_count`

Sends never block: bytes wait in the client's queue, and a client whose queue
passes the backlog (message limit + 1 MiB unless set) is closed with 1008. A
client has `patience` (10 s unless set) to finish its handshake or to answer a
close. The arena must have room for `capacity` sockets. The hub does not speak
TLS and picks no subprotocol.

Each returns updated state. A receive result distinguishes `has_event`,
`closed`, and transport/protocol error. Ping is answered with a random-masked
pong; incoming close is echoed once, and clean completion requires that close
handshake. Control events remain observable. `1006` reports abnormal EOF;
`71` malformed framing/upgrade, `110` deadline and `125` cancellation follow
standard transport error conventions.

Message limits are caller-selected, 1 byte through 16 MiB. The live sender emits
complete messages. The optional no-context compression codec requires
separate negotiation. The caller chooses server subprotocols. TLS trust/authentication is supplied
by the caller's `HttpIO`; plain TCP is not authenticated transport.

## Realtime sessions

`import "pkg:realtime" as rt` (depends on `websocket`). `realtime_event(state,
message)` turns one server message into events: `session`, `speech_started`,
`speech_stopped`, `response_started`, `audio` (decoded bytes), `transcript`,
`text`, `input_transcript`, `tool_ready`, `response_done`, `error`. A function
call is released as `tool_ready` only when its response ended `completed`. A
server `error` is an event; malformed JSON or audio ends the session (71).

Builders: `realtime_session_update`, `realtime_audio_append` (1 MiB a piece),
`realtime_audio_commit`, `realtime_audio_clear`, `realtime_user_text`,
`realtime_tool_output`, `realtime_response_create`, `realtime_response_cancel`,
`realtime_truncate(item, played_ms)`, `realtime_headers(key)`.

Over a transport: `realtime_connect_io(io, host, path, headers, deadline)`,
`realtime_send_io`, `realtime_next_io`, `realtime_close_io`. Messages are
bounded to 4 MiB. The profile is the OpenAI Realtime event protocol with the
current and beta event names; it is tested against a local peer, not the live
service. Audio is passed through in the session's format.

## Audio and RTP

`g711_decode(bytes, alaw)` and `g711_encode(pcm16, alaw)` convert signed
little-endian PCM16. The media tests exhaust μ-law encoding for all 65,536
PCM16 bit patterns and both 256-entry decode tables against values recorded
from a Go reference implementation. Matching G.711 media can pass through
without transcoding. For Opus PCM conversion use [neo-opus](../opus/README.md).
See [voice sessions](VOICE.md) for SDP, ICE, DTLS and encrypted RTP.

RTP parse/encode preserves CSRC/extensions/payload and validates wire bounds.
`rtp_order_new/push/tick` use an eight-packet window, 40 ms missing-packet wait
and discontinuity reset beyond 128 packets. Duplicate/late/lost accounting
matches traces recorded from a Go reference implementation, including sequence
wraparound.

### Adaptive jitter buffer

`jitter_new(clock, frame, floor_ms, ceiling_ms)` makes a buffer for one stream
of fixed-length frames: `clock` is the RTP clock rate, `frame` the frame length
in timestamp units (160 for 20 ms of G.711, 960 for 20 ms of Opus). Check
`jitter_ready`. The network side calls `jitter_push(buffer, ssrc, timestamp,
marker, payload, now_ms)` for each arrival, or `rtp_jitter_push(buffer, packet,
now_ms)` with a parsed packet. The playout side calls `jitter_pop(buffer,
now_ms)` once for every frame of output and carries on with `frame.state`.

| `frame.kind` | Meaning | What to do |
|---|---|---|
| 0 | Nothing to play: filling, or the stream paused | Output silence |
| 1 | A frame: `payload`, `timestamp`, `marker` | Decode it |
| 2 | The frame is lost and later ones are held; `ahead` is the next frame's payload when it is there | Conceal one frame, or recover it from `ahead` (Opus in-band FEC) |
| 3 | Nothing to play yet: the buffer is waiting or empty | Conceal one frame |

The wanted delay is the network delay that 15 of 16 of the last 256 packets
stayed under, measured against the fastest of them, plus one frame, between
the floor and the ceiling. When a frame is missing and the buffer is playing
sooner than wanted, it waits, which lengthens the delay by a frame; when the
delay has been more than two frames too long for fifty pops it drops one frame
every ten pops, faster after a burst. `jitter_target`, `jitter_depth`,
`jitter_playing` and `jitter_stats` report its state.

Measured with simulated networks, 20 ms G.711 frames, a 20 ms floor, 50 s each
after a 10 s start:

| Network delay over its minimum | Wanted delay | Wait in the buffer, median / 95% | Frames concealed |
|---|---|---|---|
| None | 20 ms | 7 / 7 ms | 0% |
| Uniform 0 to 40 ms | 56 to 59 ms | 26 / 45 ms | 0% |
| Uniform 0 to 80 ms | 91 to 97 ms | 47 / 82 ms | 0% |
| Uniform 0 to 200 ms | 202 to 212 ms | 109 / 198 ms | 0% |
| 0 to 20 ms, with a 250 ms stall every 3 s | 39 to 129 ms | 100 / 126 ms | 5.0% |
| Uniform 0 to 40 ms, 2% of packets lost | 55 to 59 ms | 46 / 65 ms | 1.9% |

A push and a pop together take under 6 µs on one x86-64 core. Limits: one
stream (a new SSRC, or a timestamp jump further than the buffer holds, starts
over), one frame length for the life of the buffer, frames up to 120 ms, a
ceiling up to 2,000 ms. The buffer drops or repeats whole frames; it does no
time-stretching. A stall that hits more than one packet in sixteen raises the
delay; a rarer one is given up, as in the fifth row. Tested only against
simulated networks, not against recorded traces of a real one.

`opus_packet` parses all four RFC 6716 frame packing modes, CBR/VBR, padding and
frame spans. It limits a packet to 48 frames and 120 ms, and a frame to 1,275
bytes. This validates encoded packet structure only. No audio is synthesized.

## STUN and secure RTP

STUN supports short-term SHA-1 MESSAGE-INTEGRITY, CRC32 FINGERPRINT and IPv4
XOR-MAPPED-ADDRESS. Integrity/fingerprint duplicates and attributes after
MESSAGE-INTEGRITY other than a final fingerprint are rejected. Transaction IDs
are 12 bytes. Authentication requires the caller's expected transaction and
nonempty key; parsing alone does not authenticate a packet.

`srtp_new(arena, master_key, master_salt, ssrc)` returns an affine owner over
private mutable Buffer state. Keys/salt are 16/14 bytes. Use independent owners
for sending/receiving and for each SSRC. `srtp_encrypt/decrypt` and
`srtcp_encrypt/decrypt` implement AES_CM_128_HMAC_SHA1_80 with KDR=0. Key
derivation uses separate RFC 3711 labels for RTP and RTCP. The sender rejects
repeated/decreasing extended packet indices to prevent nonce reuse; a receiver
has a 64-packet replay window. Tags are authenticated before plaintext release
or replay-state commitment. Aliases through references share the same history.

SRTCP uses the encrypted E bit, a 31-bit index and separate replay history. The
compound RTCP structure is validated. These profiles do not establish keys or
peer identity. Use the authenticated DTLS session in `webrtc` for key export. Do not use an unauthenticated STUN
packet or a caller-chosen key as proof of WebRTC peer authentication.

## Standard-library crypto

`p256_public`, `p256_public_valid`, `p256_ecdh`,
`ecdsa_p256_sign_sha256`, and `ecdsa_p256_verify_sha256` accept 32-byte private
scalars and uncompressed 65-byte public points. ECDSA signatures are canonical
DER; invalid/zero/out-of-order scalars and off-curve points are rejected.
Deterministic signing follows RFC 6979 SHA-256 with a bounded retry limit.
Field/order operations use sixteen 16-bit Montgomery limbs; point operations
use fixed scalar-bit iterations and mask selections. This is a source-level
design property, not an audited machine-code constant-time guarantee.

AES supports a 16-byte key, CTR and GCM with a 12-byte nonce/16-byte tag. GCM
verifies authentication before decrypting. Callers must never reuse a nonce
with the same key. The S-box uses fixed-work arithmetic rather than secret
indexed lookup tables. Payload/AAD limits are 16 MiB. SHA-1 exists solely for
legacy WebSocket/STUN/SRTP interoperability.

## Primary protocol references

- [WebSocket RFC 6455](https://www.rfc-editor.org/rfc/rfc6455)
- [MCP lifecycle 2025-06-18](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle)
- [Responses streaming events](https://developers.openai.com/api/reference/resources/responses/streaming-events)
- [RTP RFC 3550](https://www.rfc-editor.org/rfc/rfc3550)
- [Opus RFC 6716, packet framing only](https://www.rfc-editor.org/rfc/rfc6716#section-3)
- [STUN RFC 8489](https://www.rfc-editor.org/rfc/rfc8489) and [RFC 5769 vectors](https://www.rfc-editor.org/rfc/rfc5769)
- [SRTP RFC 3711](https://www.rfc-editor.org/rfc/rfc3711)
- [ECDSA deterministic signing RFC 6979](https://www.rfc-editor.org/rfc/rfc6979#appendix-A.2.5)
