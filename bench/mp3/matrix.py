"""Cross-check every advertised bitrate and sample rate. Run next to neo-codec."""
from array import array
import json
import random
import subprocess as sp
from pathlib import Path


def run(cmd, data):
    p = sp.run(cmd, input=data, capture_output=True, timeout=15)
    if p.returncode or p.stderr:
        raise ValueError((cmd, p.returncode, p.stderr[:240]))
    return p.stdout


def matrix():
    rows = []
    rng = random.Random(72)
    for hz in (48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000):
        rates = ([32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320] if hz >= 32000
                 else [8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160])
        for ch in [1, 2]:
            pcm = array("h", (rng.randrange(-28000, 28000) for _ in range(5*1152*ch))).tobytes()
            for kbps in rates:
                for vbr in [0, 1]:
                    args = list(map(str, (hz, ch, kbps, vbr)))
                    wire = run(['./neo-codec', 'enc', '1021', *args], pcm)
                    decoded = run(['./neo-codec', 'dec', '127'], wire)
                    ref = run(['ffmpeg', '-v', 'error', '-f', 'mp3', '-i', '-', '-f', 's16le', '-'], wire)
                    delta = max(abs(x-y) for x, y in zip(array('h', decoded), array('h', ref)))
                    if len(ref) != len(decoded) or len(ref) != len(pcm)+2304*ch or delta > 2:
                        raise AssertionError((args, len(ref), len(decoded), delta))
                    rows.append([hz, ch, kbps, vbr, len(wire), delta])
        print(hz, len(rows), flush=True)
    Path('matrix.json').write_text(json.dumps(rows)+'\n')
    print('passed', len(rows), 'maximum difference', max(row[-1] for row in rows))


if __name__ == '__main__':
    matrix()
