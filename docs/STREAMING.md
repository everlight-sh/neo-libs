# Keeping a provider session open

A sequential HTTP/1.1 client can reuse one verified TLS connection per origin.
[The integration test](../tests/stream_session.neo) shows the whole lifecycle.

1. Create a long-lived arena, trust roots and cancellation token. Call
   `provider_session(host, port, idle_ms)` once per origin. For example, use
   `provider_session("example.org", 443, 30000)` for a 30 second idle window.
2. Before each request, pass the current session to
   `provider_prepare(arena, session, roots, deadline, stop)`. This can also run
   during startup. Check `ok` and match `connection`. The `opened` counter
   increases on every successful handshake. Keep the token and arena live.
   Changing the token, an expired idle interval, a readable idle socket or
   a failed probe retires the old transport. The localhost test profile uses
   IPv4 loopback.
3. For `Some(link)`, use `http_tls_transport(link.socket, link.session)` with
   `responses_http_start_keepalive` or `provider_http_start_keepalive` and
   the same authority. Pass a monotonic deadline to each read. Forward text
   events immediately. A partial reply can still fail.
4. After the stream ends, call the matching `*_http_finish` and check its
   returned state. This finishes HTTP framing with a bounded drain. A
   truncated chunked body can invalidate a completed model response.
5. Call `provider_return(session, reusable)` with the matching
   `*_http_reusable` result. Pass false on cancellation or when abandoning
   a request. A completed answer can succeed with Connection close. A fully
   consumed refusal can leave the connection reusable. Check application
   success and transport reuse separately.
6. Close with `provider_disconnect` before releasing the token or arena.
   Never share this session between simultaneous requests. Use the existing
   caller-driven HTTP/2 APIs for multiplexed streams.

If a peer closes after the idle probe, the request can fail. The session
never replays a POST. The caller decides when a retry is safe.

## Batching text within a read

When the consumer wants the assembled answer, call
`responses_http_read_batch(state, deadline)` in place of
`responses_http_read(state, deadline)`. It can combine consecutive short text
deltas from one read. It never waits for another network read to fill a batch.
Non-text events retain their order. Use the original reader when measuring
individual deltas or recording the provider's original event boundaries.

For callers that supply their own HTTP body chunks, initialize `responses_new()`
and `sse_new()`, then call `responses_feed(stream, sse, bytes)` per chunk.
Always carry forward both returned states. Consume the returned events after
checking `ok`. Reject EOF unless the final stream is terminal and successful.
The [replay program](../bench/stream/replay.neo) shows the full loop.
Keep using the same API throughout a body because it can retain a partial line.

The fast path checks the response lifecycle, increasing sequence numbers,
short JSON strings and UTF-8, and the total text limit. It packs up to eight
decoded bytes per text delta. Longer deltas, Unicode escapes, complex metadata,
multi-line SSE and tool calls use the general decoder. Differential tests
compare text, ordered tool events and continuation state across chunk splits.

## Tool timing and authorization

For Responses, an `item_done` event may carry a finished call in `event.call`.
The argument stream must already be complete, and the completed item must
match the call's index, item ID, call ID, name and argument text. The hint is
optional. Only use it to start explicitly allowed, side-effect-free operations
after independently checking parameter types and bounds. Cache by call ID
within that response. Discard provisional results if the response fails.

`tool_ready` still requires a successful model completion. For operations with
side effects, wait for the HTTP finish check and application authorization too.

## A native MCP tools server

`mcp_serve_stdio(tools, invoke)` runs a synchronous JSON-RPC loop over stdin
and stdout. Pass an array of MCP tool definitions and a handler of type
`Effect<fs>(Arr u8 _,Json)->BytesResult`. Return an encoded MCP result object
or a JSON-RPC error. The handler validates its own schema. Keep logs on stderr.

This small server advertises the 2025-06-18 tools profile, accepts
`initialize`, `notifications/initialized`, `tools/list`, `tools/call` and
`ping`, and caps input at 1 MiB per line. It has no batching, pagination,
progress, in-flight cancellation or HTTP listener. The client API is unchanged.

See the [offline CPU comparison](../bench/stream/README.md) for measurements.
