"""Independent libopus peer. Only the test process loads the system library."""

import ctypes as c
import math
import os
import struct
import subprocess
import unittest
from ctypes.util import find_library

from support import RUNNER, compile


def unpack(data):
    offset = 0
    while offset < len(data):
        length, checksum = struct.unpack_from(">II", data, offset)
        offset += 8
        packet = data[offset : offset + length]
        if len(packet) != length or not 1 <= length <= 1276:
            raise ValueError("invalid packet")
        yield checksum, packet
        offset += length


def wrap(packet, checksum=0):
    return struct.pack(">II", len(packet), checksum) + packet


def signal(rate, channels, samples):
    return b"".join(
        struct.pack(
            "<h", int(15600 * math.sin(2 * math.pi * i * (443 + channel * 200) / rate))
        )
        for i in range(samples)
        for channel in range(channels)
    )


class Codec(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary = os.environ.get("OPUS_TEST_BINARY") or compile(
            "tests/opus.neo", "opus"
        )
        path = find_library("opus")
        cls.lib = c.CDLL(path) if path else None
        # The two fixed arguments of each variadic control call determine the arm64 ABI.
        if cls.lib:
            cls.lib.opus_decoder_ctl.argtypes = [c.c_void_p, c.c_int]
            cls.lib.opus_encoder_ctl.argtypes = [c.c_void_p, c.c_int]

    def neo(self, mode, rate, channels, data, *args):
        p = subprocess.run(
            RUNNER
            + [str(self.binary), mode, str(rate), str(channels), *map(str, args)],
            input=data,
            capture_output=True,
            check=False,
            timeout=30,
        )
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        return p.stdout

    def test_roundtrip_recovery_and_silence(self):
        data = signal(16000, 1, 320 * 20)
        packets = list(
            unpack(self.neo("enc", 16000, 1, data, 320, 2048, 16000, 8, 25, 0))
        )
        self.assertEqual(len(packets), 20)
        frames = [wrap(p) for _, p in packets]
        normal = self.neo("dec", 16000, 1, b"".join(frames))
        self.assertEqual(len(normal), len(data))
        self.assertTrue(any(normal))
        # Recover frame 10 from the next packet, then decode that packet normally.
        recovered = []
        for recovery in [wrap(b""), wrap(packets[11][1], 1)]:
            pcm = self.neo(
                "dec", 16000, 1, b"".join(frames[:10] + [recovery] + frames[11:])
            )
            self.assertEqual(len(pcm), len(normal))
            self.assertEqual(pcm[:6400], normal[:6400])
            self.assertTrue(any(pcm[6400:7040]))
            recovered.append(pcm[6400:7040])
        self.assertNotEqual(*recovered, "FEC produced only concealment")
        quiet = list(
            unpack(
                self.neo("enc", 16000, 1, bytes(640 * 60), 320, 2048, 12000, 5, 0, 1)
            )
        )
        self.assertEqual(len(quiet), 60)
        self.assertTrue(any(len(p) == 1 for _, p in quiet))

    def test_invalid_framing(self):
        for packet in [b"\x03\x00", b"\x02\xff", b"\x03\x3f", b"\x01abx"]:
            p = subprocess.run(
                RUNNER + [str(self.binary), "dec", "48000", "1"],
                input=wrap(packet),
                capture_output=True,
                check=False,
                timeout=5,
            )
            self.assertEqual(p.returncode, 0)
            self.assertFalse(p.stdout)
            self.assertIn(b"decode failed", p.stderr)

    def test_both_directions(self):
        lib = self.lib
        if not lib:
            self.skipTest("libopus test peer unavailable")
        modes = set()
        for rate in [8000, 12000, 16000, 24000, 48000]:
            for channels in [1, 2]:
                for ticks in [1, 2, 4, 8, 16, 24, 32, 40, 48]:
                    # Each tick is 2.5 ms.
                    app = 2051 if ticks <= 2 else (2048 if channels == 1 else 2049)
                    bitrate = rate // 2 + 8000 if channels == 1 else 64000
                    samples = rate * ticks // 400
                    with self.subTest(rate=rate, channels=channels, ticks=ticks):
                        pcm = signal(rate, channels, 3 * samples)
                        packets = list(
                            unpack(
                                self.neo(
                                    "enc",
                                    rate,
                                    channels,
                                    pcm,
                                    samples,
                                    app,
                                    bitrate,
                                    7,
                                    0,
                                    0,
                                )
                            )
                        )
                        self.assertEqual(len(packets), 3)
                        decoder = c.create_string_buffer(
                            lib.opus_decoder_get_size(channels)
                        )
                        self.assertEqual(
                            lib.opus_decoder_init(decoder, rate, channels), 0
                        )
                        out = c.create_string_buffer(23040)
                        for checksum, pkt in packets:
                            cfg = pkt[0] >> 3
                            modes.add(
                                "silk" if cfg < 12 else "hybrid" if cfg < 16 else "celt"
                            )
                            self.assertEqual(
                                lib.opus_decode(
                                    decoder, pkt, len(pkt), out, samples, 0
                                ),
                                samples,
                            )
                            rng = c.c_uint32()
                            self.assertEqual(
                                lib.opus_decoder_ctl(decoder, 4031, c.byref(rng)), 0
                            )
                            self.assertEqual(checksum, rng.value)
                        self.assertTrue(any(out.raw[: samples * channels * 2]))
                        encoder = c.create_string_buffer(
                            lib.opus_encoder_get_size(channels)
                        )
                        self.assertEqual(
                            lib.opus_encoder_init(encoder, rate, channels, app), 0
                        )
                        self.assertEqual(
                            lib.opus_encoder_ctl(encoder, 4002, bitrate), 0
                        )
                        wire = b""
                        for start in range(0, len(pcm), samples * channels * 2):
                            n = lib.opus_encode(
                                encoder, pcm[start:], samples, out, 1276
                            )
                            self.assertGreater(n, 0)
                            self.assertEqual(
                                lib.opus_encoder_ctl(encoder, 4031, c.byref(rng)), 0
                            )
                            wire += wrap(out.raw[:n], rng.value)
                        raw = self.neo("check", rate, channels, wire)
                        self.assertEqual(len(raw), len(pcm))
                        self.assertTrue(any(raw))
        self.assertEqual(modes, {"silk", "hybrid", "celt"})
