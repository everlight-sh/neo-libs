"""The storage package against a real service: set the S3_ variables of a
bucket made for this, then run this file. It writes under neo-test/ and removes
what it wrote. test_storage.py needs no service."""
import os, subprocess, tempfile, time, urllib.error, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = ['a.txt', 'photos/7/cat.jpg', 'été/日本 & co (1)+~*\'!.txt', 'x'*200, 'per%20cent', 'a=b?c#d']

def fetch(url, method='GET', body=None):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(url, body, method=method), timeout=30) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()

def lists(call):
    names = sorted(('neo-test/list/'+n for n in ('a.txt', 'a/b.txt', 'a-b.txt', 'a b+c&<d>"\'.txt', 'été.txt', '日本.txt', 'B.txt', 'z')), key=str.encode)
    for name in names: call('put', name, 'text/plain', input=b'12345')
    for size in (1, 3, 1000):
        found, after = [], ''
        while True:
            rows, after = call('list', 'neo-test/list/', after, size).decode().rsplit('more\t', 1); found += [row.split('\t')[1] for row in rows.splitlines()]; assert all(row.startswith('5 ') for row in rows.splitlines())
            if not after: break
        assert found == names, (size, found)
    for name in names: call('delete', name)
    assert call('list', 'neo-test/list/', '', 1000) == b'more\t'

def main():
    assert os.environ.get('S3_BUCKET') and os.environ.get('S3_ENDPOINT'), 'set S3_BUCKET, S3_ENDPOINT, S3_REGION, S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY'
    with tempfile.TemporaryDirectory() as folder:
        binary = Path(folder)/'storage'
        subprocess.run(['neo', 'build', ROOT/'tests/storage.neo', '-o', binary], check=True)
        def call(*args, input=b'', ok=True, **more):
            if args[0] == 'put': source = Path(folder)/'input'; source.write_bytes(input); args = (*args, source)
            r = subprocess.run([binary, *map(str, args)], capture_output=True, env={**os.environ, **more})
            assert (r.returncode == 0) == ok, (args, r); return r.stdout if ok else r.stderr.decode()
        now = int(time.time()*1000)
        lists(call)
        for name in ('neo-test/'+name for name in NAMES):
            for data in (b'hello', b'', bytes(range(256))*4000):
                call('put', name, 'text/plain', input=data); assert call('get', name) == data, name
            size, _, media = call('info', name).decode().split('\t')[0].split(' ', 2); assert (int(size), media.split(';')[0]) == (len(data), 'text/plain'), (size, media)
            link = call('link', 'GET', name, 60, now).decode(); assert fetch(link) == (200, data), link
            assert fetch(link, 'PUT', b'no')[0] == 403 and fetch(link.replace('Expires=60', 'Expires=600'))[0] == 403
            assert fetch(call('link', 'PUT', name, 60, now).decode(), 'PUT', b'sent')[0] == 200 and call('get', name) == b'sent'
            old = fetch(call('link', 'GET', name, 60, now-120000).decode())[0]; assert old in (400, 401, 403), old
            assert call('get', name, ok=False, S3_SECRET_ACCESS_KEY='wrong').startswith('13 ')
            call('delete', name); call('delete', name); assert call('get', name, ok=False).startswith('2 ')
    print(f'PASS storage service: {len(NAMES)} names, lists, reading and uploading with links, refusals')

if __name__ == '__main__': main()
