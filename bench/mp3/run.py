"""Run in a scratch directory with neo-codec and go-codec. Linux x86-64."""
from array import array
from pathlib import Path
import hashlib
import json
import math
import os
import random
import statistics
import subprocess
import sys
import time

CHUNK = 32768
SECONDS = 6
CASES = [(48000, 2, 128, 0), (44100, 2, 192, 0), (48000, 1, 64, 0), (44100, 2, 128, 1)]
TRIALS = int(sys.argv[1]) if len(sys.argv) > 1 else 9
rng = random.Random(14712)


def source(rate, channels):
    # Synthetic swept test signals, impulses, silence and band-limited noise.
    randomizer = random.Random(7702)
    pcm = array("h")
    filt = 0
    for i in range(rate * SECONDS):
        t = i / rate
        phase = t % 1
        filt = .76 * filt + randomizer.uniform(-1, 1)
        for c in range(channels):
            sweep = math.sin(2 * math.pi * phase * (210 + 90*c + (2800 - 750*c)*phase))
            value = (9200*sweep + (1200 if c else 670)*filt) * min(1., phase*7)
            if phase < .08:
                value = 0
            elif i % 17011 == 0:
                value = 21000
            pcm.append(int(value))
    return pcm.tobytes()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(args, src, dest):
    with open(src, 'rb') as inp, open(dest, 'wb') as out:
        start = time.perf_counter_ns()
        p = subprocess.Popen(args, stdin=inp, stdout=out)
        _, code, usage = os.wait4(p.pid, 0)
        elapsed = (time.perf_counter_ns() - start) / 1e6
        p.returncode = os.waitstatus_to_exitcode(code)
        if p.returncode:
            raise RuntimeError((args, p.returncode))
    return dict(cpu_ms=round((usage.ru_utime+usage.ru_stime)*1000, 3),
                elapsed_ms=round(elapsed, 3))


def group(prefix, jobs, src):
    rows = {k: [] for k in jobs}
    digests = {}
    paths = {k: Path(prefix + '-' + k) for k in jobs}
    for trial in range(TRIALS + 1):
        for k in rng.sample(list(jobs), len(jobs)):
            result = run(jobs[k], src, paths[k])
            data = paths[k].read_bytes()
            assert data
            if trial:
                assert sha(data) == digests[k], (prefix, k, trial)
                rows[k].append(result)
            else:
                digests[k] = sha(data)
    result = {}
    for k, samples in rows.items():
        median = {key: statistics.median(row[key] for row in samples) for key in samples[0]}
        # A launching Python process can inflate wait4's high-water mark.
        # Measure in separate runs from the smaller GNU time process.
        peaks = []
        for _ in range(5):
            with open(src, 'rb') as inp:
                subprocess.run(['/usr/bin/time', '-f', '%M', '-o', 'rss.txt', *jobs[k]],
                               stdin=inp, stdout=subprocess.DEVNULL, check=True)
            peaks.append(int(Path('rss.txt').read_text()))
        median['rss_kib'] = statistics.median(peaks)
        result[k] = dict(median=median, samples=samples, rss_kib=peaks,
                         sha256=digests[k], bytes=paths[k].stat().st_size)
        print(prefix, k, result[k]['bytes'], median, flush=True)
    return result, paths


def compare(src, dst, delay):
    a = array('h', src)
    b = array('h', dst)[delay:delay+len(a)]
    if len(b) != len(a):
        return dict(error='length mismatch', samples=len(b), expected=len(a))
    error = sum((x-y)**2 for x, y in zip(a, b))
    return dict(max_error=max(abs(x-y) for x, y in zip(a, b)),
                snr_db=round(10*math.log10(sum(x*x for x in a)/error), 3) if error else None)


def case(rate, channels, kbps, vbr):
    name = f'{rate}-{channels}-{kbps}-{vbr}'
    inp = Path(name + '.pcm')
    raw = source(rate, channels)
    inp.write_bytes(raw)
    opts = list(map(str, (CHUNK, rate, channels, kbps, vbr)))
    commands = {k: ['./'+k+'-codec', 'enc', *opts] for k in ('neo', 'go')}
    enc, paths = group(name+'-encode', commands, inp)
    for k, path in paths.items():
        dst = Path(name+'-check-'+k)
        run(['./go-codec', 'native', *opts], path, dst)
        quality = compare(raw, dst.read_bytes(), (1152 if k=='neo' else 1105)*channels)
        assert 'error' not in quality and (quality['snr_db'] or 0) > 8, quality
        enc[k]['signal'] = quality
        print(name, k, quality, flush=True)
    jobs = {k: ['./'+k+'-codec', 'dec', *opts] for k in ('neo', 'go')}
    jobs['mpg123'] = ['./go-codec', 'native', *opts]
    dec, out = group(name+'-decode', jobs, paths['go'])
    for k in ('neo', 'go'):
        quality = compare(out['mpg123'].read_bytes(), out[k].read_bytes(), 0)
        dec[k]['signal'] = quality
        print('vs mpg123', k, quality, flush=True)
        assert quality['max_error'] <= (2 if k == 'neo' else 4)
        assert dec[k]['bytes'] == dec['mpg123']['bytes']
    return dict(name=name, pcm_sha256=sha(raw), encode=enc, decode=dec)


if __name__ == '__main__':
    os.sched_setaffinity(0, {0})
    os.environ['GOMAXPROCS'] = '1'
    results = dict(seconds=SECONDS, chunk=CHUNK, trials=TRIALS, cases=[])
    for args in CASES:
        results['cases'].append(case(*args))
        Path('results.json').write_text(json.dumps(results, indent=2)+'\n')
