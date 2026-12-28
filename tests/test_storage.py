"""The storage package against a service that checks every signature with its
own code, which Bun's S3 client, a separate implementation, has to pass too."""
import datetime, hashlib, hmac, http.server, os, shutil, subprocess, tempfile, threading, time, unittest, urllib.parse, urllib.request, urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACCESS, SECRET, REGION, BUCKET = 'AKIDEXAMPLE', 'wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY', 'eu-west-3', 'pictures'
files, seen, failures = {}, [], []

def signature(method, path, query, headers, names, payload, stamp):
    h = lambda k, m: hmac.new(k, m.encode(), hashlib.sha256).digest()
    q = '&'.join(f'{k}={v}' for k, v in sorted((urllib.parse.quote(k, safe='-_.~'), urllib.parse.quote(v, safe='-_.~')) for k, v in query))
    canonical = '\n'.join([method, path, q, *(f'{n}:{" ".join(headers[n].split())}' for n in names), '', ';'.join(names), payload])
    scope = f'{stamp[:8]}/{REGION}/s3/aws4_request'
    text = '\n'.join(['AWS4-HMAC-SHA256', stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    return h(h(h(h(h(('AWS4'+SECRET).encode(), stamp[:8]), REGION), 's3'), 'aws4_request'), text).hex(), scope

class Service(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *_): pass
    def answer(self, status, body=b'', media=None):
        self.send_response(status); self.send_header('Content-Length', str(len(body)))
        if media: self.send_header('Content-Type', media)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(body)
    def refuse(self, status, code): self.answer(status, f'<?xml version="1.0"?><Error><Code>{code}</Code></Error>'.encode())
    def handle_any(self):
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0)); seen.append((self.command, self.path))
        if failures: return self.refuse(failures.pop(0), 'SlowDown')
        path, _, raw = self.path.partition('?'); query = urllib.parse.parse_qsl(raw, keep_blank_values=True)
        headers = {k.lower(): v for k, v in self.headers.items()}; q = dict(query)
        now = datetime.datetime.now(datetime.timezone.utc)
        if 'X-Amz-Signature' in q:
            stamp, names, given, credential = q['X-Amz-Date'], q['X-Amz-SignedHeaders'].split(';'), q.pop('X-Amz-Signature'), q['X-Amz-Credential']
            wanted, scope = signature(self.command, path, [p for p in query if p[0] != 'X-Amz-Signature'], headers, names, 'UNSIGNED-PAYLOAD', stamp); life = int(q['X-Amz-Expires'])
        else:
            a = headers.get('authorization', '')
            if not a.startswith('AWS4-HMAC-SHA256 '): return self.refuse(403, 'AccessDenied')
            parts = dict(p.strip().split('=', 1) for p in a[17:].split(',')); stamp, names, given, credential = headers['x-amz-date'], parts['SignedHeaders'].split(';'), parts['Signature'], parts['Credential']
            payload = headers['x-amz-content-sha256']; life = 900
            if payload != 'UNSIGNED-PAYLOAD' and payload != hashlib.sha256(body).hexdigest(): return self.refuse(400, 'XAmzContentSHA256Mismatch')
            if not all(n in names for n in headers if n == 'host' or n.startswith('x-amz-')): return self.refuse(403, 'AccessDenied')
            wanted, scope = signature(self.command, path, query, headers, names, payload, stamp)
        if credential != f'{ACCESS}/{scope}' or not hmac.compare_digest(wanted, given): return self.refuse(403, 'SignatureDoesNotMatch')
        age = (now-datetime.datetime.strptime(stamp, '%Y%m%dT%H%M%SZ').replace(tzinfo=datetime.timezone.utc)).total_seconds()
        if age > life: return self.refuse(403, 'AccessDenied')
        bucket, name = urllib.parse.unquote(path)[1:].split('/', 1)
        if bucket != BUCKET: return self.refuse(404, 'NoSuchBucket')
        if self.command == 'PUT': files[name] = (body, headers.get('content-type')); self.answer(200)
        elif self.command == 'DELETE': files.pop(name, None); self.answer(204)
        elif name in files: self.answer(200, *files[name])
        else: self.refuse(404, 'NoSuchKey')
    do_GET = do_PUT = do_DELETE = do_HEAD = handle_any

class Server(http.server.ThreadingHTTPServer):
    # A client that stops at its limit closes the connection.
    def handle_error(self, *_): pass

def fetch(url, method='GET', body=None):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(url, body, method=method), timeout=10) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()

def main():
    server = Server(('127.0.0.1', 0), Service); threading.Thread(target=server.serve_forever, daemon=True).start()
    endpoint = f'http://127.0.0.1:{server.server_port}'
    names = ['a.txt', 'photos/7/cat.jpg', 'été/日本 & co (1)+~*\'!.txt', 'x'*200, 'per%20cent', 'a=b?c#d']
    refused = ['', '/a', 'a/', 'a//b', '../a', 'a/../b', './a', 'a\\b', 'a\nb', 'x'*1025]
    with tempfile.TemporaryDirectory() as folder:
        binary = Path(folder)/'storage'
        subprocess.run(['neo', 'build', ROOT/'tests/storage.neo', '-o', binary], check=True)
        remote = {'S3_ENDPOINT': endpoint, 'S3_REGION': REGION, 'S3_BUCKET': BUCKET, 'S3_ACCESS_KEY_ID': ACCESS, 'S3_SECRET_ACCESS_KEY': SECRET}
        local = {'FOLDER': f'{folder}/data/files', 'KEY': 'k'*32}
        def call(where, *args, input=b'', ok=True, **more):
            if args[0] == 'put': source = Path(folder)/'input'; source.write_bytes(input); args = (*args, source)
            r = subprocess.run([binary, *map(str, args)], capture_output=True, env={'PATH': os.environ['PATH'], **where, **more})
            assert (r.returncode == 0) == ok, (args, r); return r.stdout if ok else r.stderr.decode()
        now = int(time.time()*1000)
        for where in (remote, local):
            for name in names:
                for data in (b'hello', b'', bytes(range(256))*4000):
                    call(where, 'put', name, 'text/plain', input=data); assert call(where, 'get', name) == data
                if where is remote: assert files[name] == (data, 'text/plain')
            assert call(where, 'get', 'nothing', ok=False).startswith('2 ')
            assert call(where, 'get', names[0], ok=False, LIMIT='1000')
            assert call(where, 'put', 'big', '', input=b'x'*1001, ok=False, LIMIT='1000').startswith('27 ')
            for name in refused:
                before = len(seen)
                for op in ('put', 'get', 'delete'): assert call(where, op, name, ok=False).startswith('22 '), name
                assert call(where, 'link', 'GET', name, 60, now) == b'' and len(seen) == before
            assert call(where, 'put', 'a', 'text/plain\r\nX-Evil: 1', ok=False).startswith('22 ')
            call(where, 'delete', names[1]); call(where, 'delete', names[1]); assert call(where, 'get', names[1], ok=False).startswith('2 ')
        assert not Path(folder, 'data/a').exists()
        # Links to the service: read and upload without any key; one use only as signed.
        for name in names[2:]:
            link = call(remote, 'link', 'GET', name, 60, now).decode(); assert fetch(link) == (200, files[name][0]), link
            assert fetch(link, 'PUT', b'no')[0] == 403 and fetch(link.replace('Expires=60', 'Expires=600'))[0] == 403
        assert fetch(call(remote, 'link', 'PUT', 'new/up.bin', 60, now).decode(), 'PUT', b'sent')[0] == 200 and call(remote, 'get', 'new/up.bin') == b'sent'
        assert fetch(call(remote, 'link', 'GET', names[0], 60, now-120000).decode())[0] == 403
        # Links to a folder are checked by the application.
        for name in names:
            path, query = call(local, 'link', 'GET', name, 60, now).decode().split('?'); q = dict(urllib.parse.parse_qsl(query)); assert urllib.parse.unquote(path) == '/files/'+name
            valid = lambda method='GET', n=name, e=q['expires'], s=q['signature'], t=now: call(local, 'check', method, n, e, s, t) == b'yes'
            assert valid() and valid(t=now+58000) and not valid(t=now+61000) and not valid('PUT') and not valid(n=name+'x') and not valid(e=str(int(q['expires'])+1)) and not valid(s='0'*64) and not valid(s='') and not valid(e='0'+q['expires'])
        # Trouble at the service is tried again; a refusal is not.
        failures[:] = [503, 500]; assert call(remote, 'get', names[0]) == files[names[0]][0] and not failures
        failures[:] = [503]*3; assert '503 (SlowDown)' in call(remote, 'get', names[0], ok=False)
        before = len(seen); assert call(remote, 'get', names[0], ok=False, S3_SECRET_ACCESS_KEY='wrong').startswith('13 ') and len(seen) == before+1
        # Settings that cannot work are reported before anything is sent.
        for wrong in ({'S3_ENDPOINT': 'http://example.com'}, {'S3_ENDPOINT': ''}, {'S3_ENDPOINT': endpoint+'/x'}, {'S3_SECRET_ACCESS_KEY': ''}, {'S3_BUCKET': 'a/b'}): assert call(remote, 'get', 'a', ok=False, **wrong).startswith('1 ')
        # Bun's client passes the same checks, reads our files, and signs the same links.
        bun = shutil.which('bun')
        if bun:
            script = f'''const c = new Bun.S3Client({{ endpoint: "{endpoint}", region: "{REGION}", bucket: "{BUCKET}", accessKeyId: "{ACCESS}", secretAccessKey: "{SECRET}" }});
              await c.write("from-bun.txt", "hi from bun"); console.log(await c.file("photos/9.bin").text()); console.log(c.presign("photos/9.bin", {{ expiresIn: 60, method: "GET" }}));'''
            call(remote, 'put', 'photos/9.bin', '', input=b'from neo')
            r = subprocess.run([bun, '-e', script], capture_output=True, text=True, env={k: v for k, v in os.environ.items() if 'proxy' not in k.lower()}); assert r.returncode == 0, r
            text, link = r.stdout.split('\n')[:2]; assert text == 'from neo' and call(remote, 'get', 'from-bun.txt') == b'hi from bun' and fetch(link) == (200, b'from neo')
            stamp = datetime.datetime.strptime(dict(urllib.parse.parse_qsl(link.split('?')[1]))['X-Amz-Date'], '%Y%m%dT%H%M%SZ').replace(tzinfo=datetime.timezone.utc)
            assert fetch(call(remote, 'link', 'GET', 'photos/9.bin', 60, int(stamp.timestamp()*1000)).decode()) == (200, b'from neo')
        print(f'PASS storage: {len(names)} names in a service and a folder, temporary links, refusals, retries'+(', Bun\'s S3 client' if bun else ''))

class StorageTest(unittest.TestCase):
    def test_storage(self): main()

if __name__ == '__main__': unittest.main()
