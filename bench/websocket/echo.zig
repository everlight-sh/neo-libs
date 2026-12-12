const std = @import("std");
const Io = std.Io;
pub fn main(init: std.process.Init) !void {
    const io = init.io;
    const args = try init.minimal.args.toSlice(init.arena.allocator());
    const address = try Io.net.IpAddress.parse("127.0.0.1", try std.fmt.parseInt(u16, args[1], 10));
    var listener = try address.listen(io, .{ .reuse_address = true });
    defer listener.deinit(io);
    var group: Io.Group = .init;
    defer group.cancel(io);
    while (true) {
        const stream = try listener.accept(io);
        group.concurrent(io, serve, .{ io, stream }) catch stream.close(io);
    }
}
fn serve(io: Io, stream: Io.net.Stream) void {
    defer stream.close(io);
    const one: c_int = 1;
    std.posix.setsockopt(stream.socket.handle, std.posix.IPPROTO.TCP, std.posix.TCP.NODELAY, std.mem.asBytes(&one)) catch {};
    var rb: [16384]u8 = undefined;
    var wb: [16384]u8 = undefined;
    var reader = stream.reader(io, &rb);
    var writer = stream.writer(io, &wb);
    var http = std.http.Server.init(&reader.interface, &writer.interface);
    var req = http.receiveHead() catch return;
    const key = switch (req.upgradeRequested()) {
        .websocket => |k| k orelse return,
        else => return,
    };
    var ws = req.respondWebSocket(.{.key=key}) catch return;
    ws.flush() catch return;
    while (true) {
        const msg = ws.readSmallMessage() catch return;
        ws.writeMessage(msg.data, msg.opcode) catch return;
    }
}
