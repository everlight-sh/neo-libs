#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
out="$PWD/build/stream"
mkdir -p "$out"
"${NEO:-neo}" build bench/stream/replay.neo --opt-level 3 -o "$out/neo"
cd bench/stream
go build -o "$out/go" replay.go
cargo build --release --locked --target-dir "$out/target"
cp "$out/target/release/replay" "$out/rust"
