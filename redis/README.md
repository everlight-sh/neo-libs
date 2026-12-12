# Redis client source package

`import "pkg:redis"` after adding a locked path dependency, or import
`src/lib.neo` directly. The RESP2 and RESP3 wire protocol in Neo, for Redis,
Valkey and other servers that speak it; no C client, subprocess or other
runtime.

Pass a caller-owned `HttpIO<C>` (plain TCP or verified TLS, opened and closed
by the caller) to `redis_connection(io)`. Every call takes the connection and
a monotonic deadline and gives the connection back in its reply:

```neo
let redis=redis_connection(http_plain_transport(socket,cancel)) in
let set=redis_set(redis,"greeting","hello",deadline) in
let got=redis_get(set.connection,"greeting",deadline) in ... redis_text(got.value)
```

`redis_command(connection,words,deadline)` sends any command as its words;
`redis_ping`, `redis_auth`, `redis_hello3`, `redis_select`, `redis_get`,
`redis_set`, `redis_set_for` (lifetime in milliseconds), `redis_set_new`
(only when absent), `redis_del`, `redis_exists`, `redis_incr_by`,
`redis_expire`, `redis_hset`, `redis_hget`, `redis_hgetall`, `redis_lpush`,
`redis_rpop`, `redis_publish` and `redis_subscribe` are that with the words
filled in. `redis_send` and `redis_receive` are the two halves: send several
commands and then receive as many replies for a pipeline, or receive what the
server pushes after `redis_subscribe`.

A reply's value is read with `redis_kind` (null, simple text, error, integer,
text, array, map, double, boolean, set, push, big number), `redis_text`,
`redis_int`, `redis_is_null`, `redis_count`, `redis_item(value,index)` and
`redis_field(value,name)` (a map, or the flat key/value array RESP2 gives for
`HGETALL`). Values nest, and texts are the server's bytes, so keys and values
are binary-safe.

A reply the server marks as an error has `ok` false, `error.code` 1 and the
server's text as `error.message`; the connection stays usable. A transport
failure, a reply that is not RESP, nesting deeper than 32 or a reply over
64 MiB has `ok` false and `redis_ok(connection)` false: close that
connection. Nothing is retried.

Use `redis_pool_put` and `redis_pool_take` for eligible idle connections.
`redis_slot`, `redis_redirect`, `redis_sentinel_lookup` and
`redis_sentinel_address` help the caller choose a route. Validate targets
against trusted configuration before connecting. The caller owns failover,
ASKING, retries, reconnection and caching.

Tested (`tests/test_redis.py`) against an independent RESP peer written in
Python: binary keys and values, nulls and empty texts, integers, server
errors, hashes, a pipeline, nested arrays delivered a byte at a time, a 3 MB
value, RESP3 maps, booleans, doubles, sets, big numbers and verbatim texts, a
subscription, and a malformed reply. A second test runs the helpers against a
real `redis-server` or `valkey-server` when one is on PATH; it is skipped
otherwise. This check passed against an isolated Redis 8.0.2 on Linux x86-64.
