"""Independent Layer III streams, framing, channel order and corruption checks."""
from array import array
import math
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest

from support import RUNNER, compile, run


RATES = (48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000)
MPEG1 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
LSF = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)


def signal(rate, channels):
    rng = random.Random(12)
    pcm = array('h')
    for i in range(rate // 4 + 19):
        for c in range(channels):
            t = i / rate
            x = 12000 * math.sin(t * (1540 + 4200*c + t*4100))
            if i == rate // 8:
                x = 22000
            pcm.append(0 if t < .06 else round(x + rng.uniform(-150, 150)))
    return pcm.tobytes()


def rates(wire, hz, channels):
    pos = 0
    while pos < len(wire):
        sync, b, c, d = wire[pos:pos+4]
        assert sync == 255 and b & 0xe6 == 0xe2
        version = b >> 3 & 3
        assert (44100, 48000, 32000)[c >> 2 & 3] // {3: 1, 2: 2, 0: 4}[version] == hz
        assert (1 if d >> 6 == 3 else 2) == channels
        rate = (MPEG1 if version == 3 else LSF)[c >> 4]
        assert rate > 0
        pos += (144000 if version == 3 else 72000) * rate // hz + (c >> 1 & 1)
        yield rate
    assert pos == len(wire)


class MP3Stream(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary = compile('tests/mp3_stream.neo', 'stream-mp3')

    def check_pcm(self, actual, expected, tolerance=2):
        self.assertEqual(len(actual), len(expected))
        self.assertLessEqual(max(abs(x-y) for x, y in zip(array('h', actual), array('h', expected))), tolerance)

    def rejected(self, data, *args):
        p = subprocess.run(RUNNER + [str(self.binary), *map(str, args)], input=data,
                           capture_output=True, timeout=15)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn(b'at frame', p.stderr)

    def test_rates_channel_order_and_gapless(self):
        for rate in RATES:
            for ch in (1, 2):
                with self.subTest(rate=rate, ch=ch):
                    raw = signal(rate, ch)
                    kbps = (80 if rate >= 32000 else 48) * ch
                    file = run(self.binary, 'file', 4096, rate, ch, kbps, 0, data=raw)
                    self.assertIn(b'Info', file[:48])
                    self.assertEqual(set(rates(file, rate, ch)), {kbps})
                    out = run(self.binary, 'dec', 83, data=file)
                    self.assertEqual(len(out), len(raw))
                    samples = array('h', raw)
                    error = sum((x-y)**2 for x, y in zip(samples, array('h', out)))
                    self.assertLess(error, .05 * sum(x*x for x in samples))

    def test_chunk_boundaries_and_variable_bitrates(self):
        raw = signal(44100, 2)
        for vbr in (0, 1):
            wire = run(self.binary, 'enc', 65536, 44100, 2, 128, vbr, data=raw)
            self.assertEqual(wire, run(self.binary, 'enc', 337, 44100, 2, 128, vbr, data=raw))
            values = set(rates(wire, 44100, 2))
            if vbr:
                self.assertGreater(len(values), 1)
            else:
                self.assertEqual(values, {128})
            decoded = run(self.binary, 'dec', 65536, data=wire)
            self.assertEqual(decoded, run(self.binary, 'dec', 11, data=wire))
            file = run(self.binary, 'file', 65536, 44100, 2, 128, vbr, data=raw)
            self.assertTrue(file.endswith(wire))
            tag = b'ID3\x04\x00\x00\x00\x00\x01\x00' + bytes(128)
            tagged = tag + file + b'TAG' + bytes(125)
            self.assertEqual(run(self.binary, 'dec', 7, data=tagged), decoded[4608:4608+len(raw)])

    def test_rate_extremes_silence_and_exact_flush(self):
        for hz, kbps in [(24000, 8), (8000, 160), (32000, 320), (48000, 32)]:
            raw = bytes(1152*2*2)
            wire = run(self.binary, 'enc', 1152, hz, 2, kbps, 0, data=raw)
            self.assertEqual(set(rates(wire, hz, 2)), {kbps})
            self.assertEqual(run(self.binary, 'dec', 211, data=wire), bytes(len(raw)+4608))

    def test_larger_file_and_split_samples(self):
        # At 8 kHz mono and the maximum bitrate, encoded data can be
        # larger than the PCM and exceed the compressed feed limit.
        pcm = signal(8000, 1) * 28
        wire = run(self.binary, 'file', 4096, 8000, 1, 160, 0, data=pcm)
        self.assertGreater(len(wire), 131072)
        decoded = run(self.binary, 'read', 4096, data=wire)
        self.assertEqual(len(decoded), len(pcm))
        self.assertEqual(decoded, run(self.binary, 'dec', 1291, data=wire))
        tiny = bytes(4)
        file = run(self.binary, 'file', 1, 48000, 2, 128, 0, data=tiny)
        self.assertEqual(run(self.binary, 'dec', 1, data=file), tiny)

    def test_invalid_inputs(self):
        for args in [(44101, 2, 128), (48000, 0, 128), (48000, 3, 128),
                     (48000, 1, 8), (16000, 1, 320), (22050, 2, 123)]:
            self.rejected(bytes(512), 'enc', 99, *args, 0)
        self.rejected(b'x', 'enc', 7, 44100, 2, 128, 0)
        self.rejected(b'', 'enc', 7, 44100, 1, 128, 0)
        mp = run(self.binary, 'enc', 4096, 48000, 2, 128, 0, data=signal(48000, 2))
        for bad in (b'', b'ID3', b'ID3\x04\x00\x00\x00\x00\x00\x7f', b'\xff\xfb\0\0',
                    mp[:4]+b'\x80'+mp[5:], mp[:6]+b'\xff\xff\xff'+mp[9:], mp[:-1],
                    mp+b'\x00', mp+mp[:13]):
            self.rejected(bad, 'dec', 541)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'independent FFmpeg decoder')
    def test_decoded_by_ffmpeg(self):
        for hz in RATES:
            for ch in (1, 2):
                with self.subTest(hz=hz, ch=ch):
                    raw = signal(hz, ch)
                    kbps = (64 if hz >= 32000 else 32) * ch
                    wire = run(self.binary, 'enc', 513, hz, ch, kbps, 1, data=raw)
                    ref = subprocess.check_output(['ffmpeg', '-v', 'error', '-f', 'mp3', '-i', '-',
                                                   '-f', 's16le', '-'], input=wire, timeout=15)
                    self.check_pcm(run(self.binary, 'dec', 131, data=wire), ref)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg with libmp3lame')
    def test_external_joint_stereo_vbr_and_mono(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'input.mp3'
            for hz in RATES:
                for ch in (1, 2):
                    with self.subTest(hz=hz, ch=ch):
                        raw = signal(hz, ch)
                        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 's16le', '-ar', str(hz),
                                        '-ac', str(ch), '-i', '-', '-c:a', 'libmp3lame', '-q:a', '3', path],
                                       input=raw, check=True, timeout=15)
                        ref = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', path,
                                                       '-f', 's16le', '-'], timeout=15)
                        self.assertEqual(len(raw), len(ref))
                        self.check_pcm(run(self.binary, 'dec', 113, data=path.read_bytes()), ref)

    @unittest.skipUnless(shutil.which('lame'), 'LAME CLI for protected frames')
    def test_protected_frames(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'crc.mp3'
            raw = signal(44100, 2)
            subprocess.run(['lame', '--silent', '-r', '-s', '44.1', '-p', '-m', 'j', '-', path],
                           input=raw, check=True, timeout=15)
            wire = path.read_bytes()
            self.assertEqual(len(run(self.binary, 'dec', 23, data=wire)), len(raw))
            self.rejected(wire[:4]+bytes([wire[4] ^ 1])+wire[5:], 'dec', 1000)
