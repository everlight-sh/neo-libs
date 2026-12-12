# WebSocket binary echo

Median verified round trips per second on apteva-test, a Linux x86-64 VM with two AMD EPYC Genoa vCPUs. Higher is better. [All 112 measurements](apteva-test.json) are included.

| Clients | Payload | Neo | Go | Rust | Zig |
|---:|---:|---:|---:|---:|---:|
| 1 | 64 B | 36,134 | 34,998 | **39,508** | 39,385 |
| 1 | 4 KiB | 26,086 | 26,336 | 31,535 | **31,804** |
| 16 | 64 B | **121,551** | 117,009 | 99,186 | 81,032 |
| 16 | 4 KiB | 64,845 | **68,647** | 65,610 | 67,683 |

The Neo hub leads one case. The largest shortfall is 18.0% relative to Zig with one client sending 4 KiB. Close medians can change order on a shared VM. These results apply to the selected library, buffering and concurrency strategy in each server.

- Neo 0.2.22 with the neo-libs WebSocket hub and one reactor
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
