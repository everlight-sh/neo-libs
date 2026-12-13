# WebSocket binary echo

Median verified round trips per second on apteva-test, a Linux x86-64 VM with two AMD EPYC Genoa vCPUs. Higher is better. [All 112 measurements](apteva-test.json) are included.

| Clients | Payload | Neo | Go | Rust | Zig |
|---:|---:|---:|---:|---:|---:|
| 1 | 64 B | 38,856 | 35,692 | 39,576 | **39,784** |
| 1 | 4 KiB | 31,430 | 26,808 | 33,584 | **33,611** |
| 16 | 64 B | **128,453** | 123,627 | 105,245 | 103,287 |
| 16 | 4 KiB | **69,577** | 65,199 | 63,881 | 54,558 |

The Neo hub leads both 16-client cases. With one client, it trails Zig by 2.3% at 64 B and 6.5% at 4 KiB. Close medians can change order on a shared VM. These results apply to the selected library, buffering and concurrency strategy in each server.

- Neo 0.2.25 with the neo-libs WebSocket hub and one reactor
- Go 1.25.14 with Gorilla WebSocket 1.5.3 and a goroutine per connection
- Rust 1.99.1 with tungstenite 0.28 and a thread per connection
- Zig 0.17.0 with std.http.WebSocket and concurrent Io tasks

The server runs on CPU 0. The same Go driver runs on CPU 1. Both use GOMAXPROCS=1 and NEO_THREADS=1. The driver opens persistent uncompressed plain WebSockets on loopback and warms each with 100 exchanges before timing. Each client sends a masked binary frame with a sequence number and client ID, validates the entire echoed payload and opcode, then sends the next. Seven randomized rounds per case run for two seconds each. Timing includes response validation and the final replies. Connection setup, TLS, pipelining, memory and wide-area latency are outside this test.

## Reproduce from the repository root

Use a two-CPU Linux machine with the toolchains above, Python 3, taskset and iproute2. Run the measurement with permission to create a private network namespace. The driver writes build/ws/ws.json.

```sh
sh bench/websocket/build.sh
cd build/ws
unshare -n sh -ec 'ip link set lo up
python3 ../../bench/websocket/bench.py'
```
