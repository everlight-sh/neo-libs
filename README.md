# Neo libraries

Optional source packages for the Neo programming language: protocol, media and
web libraries written in Neo. Protocol implementations live here; the language,
ownership model, buffers, reactor, TLS, crypto and OS I/O come from the Neo
compiler and its standard library.

Each top-level directory with a `neo.toml` is one package. The packages are
plain source. Neo can use this repository as a tagged registry snapshot or
read packages from a local checkout. Protocols compile into the application.

## Status

Every package implements the profile stated in the table below, and none of
them claims more than its row says. Every package except `document-store` has
a test program under `tests/`; `document-store` has none in this repository.

- Usable on their own within the stated profile: `jsonrpc`, `mcp` (stdio and Streamable HTTP),
  `websocket` (client and server), `html`, `dom`, `jwt`, `oauth2`, `postgres`,
  `redis`, `sqlite`,
  `web-security`, `web-cache` and `document-store`.
- Narrow building blocks: `http-client` (pool bookkeeping only), `http-server`
  (streaming writer and SSE only), `providers` (three providers' text/tool
  profile), and the media and transport-security primitives `audio`, `rtp`,
  `opus-packet`, `stun` and `srtp`.

The [voice checks](docs/VOICE.md) cover two-way PCMU and Opus between Chrome,
Firefox and Safari on one machine. Live service and wide-area interoperability
remain unverified. See [media profiles](docs/NEXT.md) and the
[readiness check](tests/readiness.py) for limits.

The cryptographic and security-sensitive code here and in the standard library
is experimental and has not had an independent security audit.

## Packages

All packages are independently versioned source packages, currently `0.1.0`,
except `storage`, which is `0.3.0`: it is also an extension that
`neo add storage` installs, and needs Neo 0.3.0.

| Package | Implemented profile | Main limitations |
|---|---|---|
| `jsonrpc` | JSON-RPC 2.0 envelopes, typed results/errors, duplicate-key rejection | No batch client |
| `mcp` | [Native stdio tools server](docs/STREAMING.md) and client initialization, tools, ping and notifications over stdio and Streamable HTTP, bounded stdio pipelines, resumable HTTP event responses and bearer token replacement | No unsolicited GET feed, automatic login or general multiplexing |
| `providers` | Streaming decoders with one event vocabulary for OpenAI Responses, Anthropic Messages (text, tool use, thinking blocks kept with their signatures) and OpenAI-style chat completions; request, tool-result and continuation builders; [batched Responses text, bounded continuations and multiplexed sessions](docs/STREAMING.md) with HTTP/1.1 fallback for all three | No non-streaming calls, no automatic POST retries or cross-provider failover, no citations, no server-tool result handling; realtime sessions are in `realtime` |
| `realtime` | Realtime model sessions over WebSocket (the OpenAI Realtime event protocol, current and beta event names): session set-up, audio in and out, transcripts, function calls released only when their response completed, interruption (cancel and truncate), bounded PCM queues, paced ticks, reconnect generations and orderly close; pure decoder and builders plus transport calls | Tested against a local peer only, not the live service; no WebRTC or SIP transport, caller owns devices and tick scheduling |
| `websocket` | Client upgrade and server handshake (request parsing, 101 answer, refusals, subprotocol choice), live TCP/TLS transport callbacks on both sides, a hub that serves many clients of one plain TCP listener from one task (non-blocking, per-client queues, slow clients closed), masking, fragmentation, control frames, automatic pong/close, bounded messages | Optional permessage-deflate requires explicit negotiation with both contexts reset. The hub is plain TCP only (TLS per connection through the transport calls, or a terminating proxy) |
| `http-client` | Origin-keyed bounded HTTP/1.1 keep-alive pool bookkeeping | Caller owns actual sockets, deadlines and eviction cleanup |
| `http-server` | Chunked HTTP/1.1 streaming writer and SSE encoding/flush | No routing or authentication API |
| [`web-security`](web-security/README.md) | Signed sessions with per-user revocation, CSRF, PBKDF2 passwords, file-locked rate limiting per account or client address | Application owns authorization and secret management |
| [`web-cache`](web-cache/README.md) | Atomic TTL/tagged file cache with a fixed slot count, value cap and expiry sweep; bounded revalidation queue | No distributed coordination |
| [`document-store`](document-store/README.md) | File-locked pure JSON transactions, fsync and atomic replacement | Local 16 MiB documents, no indexes or relational queries |
| [`postgres`](postgres/README.md) | v3 wire, SCRAM-SHA-256, text or binary Bind parameters, bounded COPY IN/OUT and pool bookkeeping | Caller owns TCP/TLS and binary encodings. Text query results only |
| [`redis`](redis/README.md) | RESP2/RESP3 commands, pipelines, subscriptions, bounded idle pool, hash slots, MOVED/ASK and Sentinel helpers | Caller manages connection, routing, retries and failover |
| [`sqlite`](sqlite/README.md) | Table and rowid reads, whole-file writes, cooperative transactions and captured WAL snapshot reads | No SQL engine, indexed writes, incremental updates, live WAL or native SQLite writer coordination |
| [`storage`](storage/README.md) | Files in a folder or an S3-compatible service: save, read, list, delete, temporary links, answers for uploads; Neo's `storage` extension with its command | Files whole in memory, no multipart uploads or ranges; Amazon S3 itself untested |
| [`jwt`](jwt/README.md) | Native RS256/JWKS signature and OIDC code-flow ID-token validation | RSA 2048–4096/e65537 only; no signing, discovery or encrypted JWT |
| [`oauth2`](oauth2/README.md) | Authorization code, PKCE S256, bound state, OIDC ID token and userinfo, same-origin discovery and token refresh | Caller owns trusted HTTPS transport, credential storage and provider integration |
| `audio` | PCM16 and G.711 μ-law/A-law, G.722 at 64 kbit/s (bit-exact with a Go reference), resampling between 8, 16, 24 and 48 kHz, frame voice detection, duration/rate and voiced-sample checks, fixed mono Opus SILK and [streaming MP3](docs/MP3.md) with mono, stereo, CBR and VBR | Only the profiles in [the codec notes](docs/NEXT.md) |
| `rtp` | RTP framing, a bounded reorder/loss policy checked against traces recorded from a Go reference implementation, an [adaptive jitter buffer](docs/API.md#adaptive-jitter-buffer) for fixed-length audio frames, and telephone events (RFC 4733 DTMF) | One source per queue; authenticate before admitting packets. The jitter buffer drops or repeats whole frames and is tested against simulated networks only |
| `opus-packet` | RFC 6716 TOC/frame packing validation and sample counts | Framing only |
| [`opus`](opus/README.md) | Single-stream fixed-point SILK, hybrid and CELT encoding and decoding, mono/stereo, PLC, FEC and DTX | PCM16 at five supported rates. No container, surround or DRED |
| `stun` | Binding request, short-term and long-term integrity, fingerprint, IPv4 XOR addresses, any attribute read or written, error codes | IPv4 only; see `ice` and `turn` for the protocols built on it |
| `srtp` | AES_CM_128_HMAC_SHA1_80 SRTP/SRTCP, KDR=0, one SSRC/direction, replay protection | Keys come from the caller (Neo's `std:dtls` exports them); no MKI or header encryption |
| `sdp` | Session descriptions: parse and write, audio offers and answers with codec choice, direction and packet time | Audio only in the offer/answer helpers; no bundle or simulcast logic |
| `sip` | SIP messages, URIs and headers, stream framing, digest authentication (MD5, SHA-256, their -sess forms), RFC 3261 client and server transactions with timers, dialogs, DTMF by INFO; calls placed to and answered from a Go SIP stack over UDP | The caller owns sockets and clocks; no registrar, proxy, TLS/WebSocket transport or forking |
| `rtcp` | Sender and receiver reports, source descriptions, goodbye, NACK, PLI, FIR and REMB, compound packets, receiver statistics (loss, jitter, round trip); bytes equal to a Go reference | No extended reports, transport-wide feedback or SRTCP (see `srtp`) |
| `turn` | TURN client over UDP: allocate with long-term credentials, refresh and release, permissions, Send/Data indications, channel binding and channel data; checked against a Go TURN server | UDP to the server only; IPv4; no TCP allocations |
| `webrtc` | Single-component ICE/DTLS, SRTP, [browser voice](docs/VOICE.md) with Opus and PCMU, ordered SCTP channel | One audio stream, host signalling and packet delivery. Browser data channels unverified |
| `ice` | ICE agent as a value: candidates and their SDP lines, pair priorities, connectivity checks, regular nomination, role conflict, peer-reflexive candidates, consent checks; connects to a Go ICE agent in both roles | The caller gathers candidates and owns the socket; no ICE-lite, TCP candidates, trickle signalling helpers or restarts |
| `html` | WHATWG tokenizer: tags, attributes, comments, doctypes, processing instructions, script data escapes, RCDATA/RAWTEXT/PLAINTEXT, CDATA in foreign content, the full named-reference table; 6,700/6,700 html5lib-tests tokenizer cases that start in the data state | Other initial states are driven by the tree builder, not tested standalone; parse errors are not reported |
| `dom` | DOM node store; WHATWG tree construction (all insertion modes, adoption agency, foster parenting, SVG/MathML, templates, fragments, parser-time single-select `<selectedcontent>` mirroring): 1,967/1,973 html5lib tree-construction tests from web-platform-tests; CSS selectors (Selectors 4 subset) with querySelector/All, matches and relative :has() selectors, checked against soupsieve; attribute and text mutation | No live selection updates, declarative shadow roots, nested :has() or pseudo-elements; scripted tests need a JS engine |

See [API/profile notes](docs/API.md) and the [readiness matrix](docs/readiness.json).

## Using a package

With Neo 0.2.27, select a package from the v0.10.0 snapshot in your
application’s `neo.toml`. The tag identifies the collection. Each package
has its own version.

```toml
[package]
name="my-app"
version="0.1.0"
entry="src/main.neo"
[dependencies]
websocket={registry="https://github.com/everlight-sh/neo-libs.git",tag="v0.10.0",version="0.1.0"}
```

Run `neo pkg fetch` to download the snapshot, then `neo pkg lock` and
`neo pkg verify`. Import it with `import "pkg:websocket" as ws`.
For a local checkout, use
`websocket={path="../neo-libs/websocket",version="0.1.0"}` and skip the fetch.

`neo pkg lock` writes `neo.lock`, which records each dependency's name, version,
path and the SHA-256 of its Neo sources and manifest. Dependencies are therefore
locked by content. `neo pkg verify` fails when a dependency's source no longer
matches the lock. Review and commit `neo.lock`. `neo pkg vendor` copies the
locked sources into the consumer so that it no longer needs the original paths.

Some packages depend on others (`mcp` on `jsonrpc`, `srtp` on `rtp`, `dom` on
`html`, `oauth2` on `jwt`). After changing a package's source, run
`neo pkg lock` in each dependent that keeps its own `neo.lock` (`mcp` for
`jsonrpc`, `srtp` for `rtp`) and then at the repository root.

## Standard-library foundations

The packages rely on these parts of the Neo standard library: a bounded
multi-descriptor reactor, scoped TCP listeners and UDP sockets,
cancellation-aware network I/O, process stdin half-close, private mutable
buffers, response headers and reusable HTTP framing. The reactor uses kernel
poll and explicit state machines; this is not an M:N async scheduler.

Crypto used by the packages is Neo SHA-1/HMAC-SHA1 for legacy protocol
compatibility, AES-128/CTR/GCM, SHA-384/512, P-256 ECDH/ECDSA with RFC 6979
signing and P-384 ECDSA verification. TLS 1.3 negotiates AES-128-GCM or
ChaCha20-Poly1305 with X25519, or P-256 after a HelloRetryRequest. It verifies
RSA-PSS or ECDSA (P-256, P-384) CertificateVerify, and certificate chains signed
with SHA-256, SHA-384 or SHA-512, including mixed RSA/EC issuers. Trust anchors
are explicit; `tls_system_roots` loads the system bundle. These implementations
are experimental and have not had an independent security audit.

## Build and test

Run from this directory using Neo 0.2.27.
It includes the record ownership correction needed for the WebRTC tests.
The released v0.4.0 source remains available for Neo 0.2.21.

```sh
neo pkg verify
python3 -m unittest discover -s tests -p 'test_*.py'
python3 tests/readiness.py
```

`NEO` selects another compiler binary. No Neo source checkout is needed; run
the language suite from a Neo checkout with `neo test`. Independent
test peers additionally require OpenSSL and libopus; these are test tools
and are never linked into or called by the Neo library implementations.

Some tests need optional inputs and are skipped without them:

- The html5lib conformance runs need `HTML5LIB_TESTS` (an html5lib-tests
  checkout) and `TREE_CONSTRUCTION_TESTS` (the web-platform-tests
  `html/syntax/parsing/resources` directory). The selector checks need
  beautifulsoup4, soupsieve and html5lib.
- The Opus comparisons use libopus and the MP3 comparisons use FFmpeg and LAME.
- Set `ICE_PEER`, `SIP_PEER`, `TURN_PEER` and `NEO_CHANNEL_PEER` to the
  corresponding Go peer executables built under `tests/peers/`.
- Redis integration uses a temporary loopback instance of redis-server or valkey-server.

The G.711 and RTP reorder expectations in `tests/fixtures/` were recorded from
a Go reference implementation that is not part of this repository; the tests
compare against the checked-in values. `srtp` is tested here against the
RFC 3711 key-derivation vectors and for sender nonce-reuse rejection only:
this repository has no interoperability test for SRTP/SRTCP packet protection,
decryption or replay handling.

Run `tests/web_foundations.neo` separately with a temporary directory
as its only argument. See [the PostgreSQL notes](postgres/README.md)
for the standalone `tests/postgres_real.neo` server check.

Set `NEO_TARGET=aarch64-unknown-linux-gnu` inside a native Linux ARM64 tools
environment. Build outputs are separated by target. Set
`NEO_TARGET=x86_64-unknown-linux-gnu QEMU_RESERVED_VA=4G` for the recorded
x86-64 correctness checks under the VM's binfmt QEMU interpreter. An explicit
`NEO_RUNNER=qemu-x86_64` also works where that tool is installed in the test
container. Emulator results are not native performance data. The reservation
avoids the intermittent failures observed with automatic guest address placement;
no Neo source change was used to obtain the passing emulated results.

The packaging test vendors eleven of the libraries, deletes their original
source dependencies, then builds and runs a locked consumer. No registry service
is required. The application still needs the Neo compiler's standard library at
build time.

## Standalone scope

Linux executables use direct kernel calls, with no C source runtime, libc,
shared libraries, ELF interpreter or imported functions. Tests audit ELF headers
and undefined symbols and run selected executables in an empty chroot containing
only the executable. Kernel networking and random generation remain OS services.

On Apple Silicon, tests allow only `_dladdr` and `_dispatch_apply_f` imports
from libSystem. The standalone guarantee applies to Linux. Python, Go,
OpenSSL, libopus and FFmpeg are independent test peers.

## Evidence and remaining work

[Verification](docs/VERIFICATION.md) records completed tests and the Linux ELF
and empty-root audit.

See [implementation limits and test commands](docs/NEXT.md) for the current
profiles and [WebSocket benchmarks](bench/websocket/README.md) for measured
echo throughput against Go, Rust and Zig. WAN voice workloads and independent
security review remain open.

## Licence

[MIT](LICENSE) except for the translated Opus codec, which carries its own
[licence and patent notices](opus/COPYING) and [source credits](opus/NOTICE).
