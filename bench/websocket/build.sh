#!/bin/sh
# Build the echo servers and the common load generator outside the source tree.
set -eu
cd "$(dirname "$0")/../.."
out="$PWD/build/ws"
mkdir -p "$out"
"${NEO:-neo}" build bench/websocket/echo.neo --opt-level 3 -o "$out/neo"
cd bench/websocket
go build -mod=readonly -o "$out/go" echo.go
go build -mod=readonly -o "$out/load" load.go
cargo build --release --locked --target-dir "$out/target"
cp "$out/target/release/echo" "$out/rust"
zig build-exe echo.zig -O ReleaseFast -femit-bin="$out/zig"
