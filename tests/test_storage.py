"""The storage package against a service that checks every signature with its
own code, which Bun's S3 client, a separate implementation, has to pass too."""
import datetime, email.utils, hashlib, hmac, http.server, json, os, shutil, ssl, subprocess, tempfile, threading, time, unittest, urllib.parse, urllib.request, urllib.error
from xml.sax.saxutils import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACCESS, SECRET, REGION, BUCKET = 'AKIDEXAMPLE', 'wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY', 'eu-west-3', 'pictures'
files, seen, failures = {}, [], []
MODIFIED = 1445412480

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
        if status == 200: self.send_header('Last-Modified', email.utils.formatdate(MODIFIED, usegmt=True))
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
        # Services sign the path that they decode and encode again themselves.
        if path != urllib.parse.quote(urllib.parse.unquote(path), safe='/-_.~'): return self.refuse(403, 'SignatureDoesNotMatch')
        bucket, _, name = urllib.parse.unquote(path)[1:].partition('/')
        if bucket != BUCKET: return self.refuse(404, 'NoSuchBucket')
        if not name:
            if self.command != 'GET' or q.get('list-type') != '2': return self.refuse(501, 'NotImplemented')
            found = sorted((n for n in files if n.startswith(q.get('prefix', '')) and n.encode() > q.get('start-after', '').encode()), key=str.encode); count = int(q['max-keys'])
            when = datetime.datetime.fromtimestamp(MODIFIED, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
            items = ''.join(f'<Contents><Key>{escape(n, {chr(34): "&quot;", chr(39): "&#39;", "é": "&#xE9;"})}</Key><LastModified>{when}</LastModified><ETag>&quot;x&quot;</ETag><Size>{len(files[n][0])}</Size></Contents>' for n in found[:count])
            return self.answer(200, f'<?xml version="1.0" encoding="UTF-8"?>\n<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><Name>{BUCKET}</Name><KeyCount>{len(found[:count])}</KeyCount><IsTruncated>{str(len(found) > count).lower()}</IsTruncated>{items}</ListBucketResult>'.encode(), 'application/xml')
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

def listed(text):
    rows, more = text.decode().rsplit('more\t', 1); out = []
    for row in rows.splitlines():
        head, name = row.split('\t'); size, modified, media = head.split(' ', 2); out.append((name, int(size), int(modified), media))
    return out, more

def check_lists(call, remote, local, folder, now):
    """Both kinds of storage list the same names in the same order, page by page."""
    want = {'l/a.txt': 1, 'l/a/b.txt': 2, 'l/a/c/d.txt': 3, 'l/a-b.txt': 4, 'l/a b+c&d.txt': 5, 'l/<x>"\'.txt': 6, 'l/été.txt': 7, 'l/日本.txt': 8, 'l/B.txt': 9, 'l/zz.png': 10, 'l/per%20cent&amp;.txt': 11}
    want |= {f'l/many/{i}.txt': 12 for i in range(37)}
    order = sorted(want, key=str.encode)
    for where in (remote, local):
        for name, size in want.items(): call(where, 'put', name, 'text/plain', input=b'x'*size)
        found, more = listed(call(where, 'list', 'l/', '', 1000)); assert [f[0] for f in found] == order and more == '', found
        assert all(f[1] == want[f[0]] for f in found) and dict((f[0], f[3]) for f in found)['l/zz.png'] == 'image/png'
        assert all(f[2] == MODIFIED*1000 for f in found) if where is remote else all(abs(f[2]-now) < 600000 for f in found)
        for size in (1, 7, len(order)):
            pages, after = [], ''
            while True:
                found, after = listed(call(where, 'list', 'l/', after, size)); pages += [f[0] for f in found]; assert len(found) <= size
                if not after: break
            assert pages == order, (size, pages)
        for prefix in ('l/a', 'l/a/', 'l/many/1', 'l/été', 'l/a b+', 'nothing/', 'l/a.txt'):
            assert [f[0] for f in listed(call(where, 'list', prefix, '', 1000))[0]] == [n for n in order if n.startswith(prefix)], prefix
        assert [f[0] for f in listed(call(where, 'list', '', '', 1000))[0]][-1] and call(where, 'list', '', '', 0, ok=False).startswith('22 ') and call(where, 'list', '', '', 1001, ok=False).startswith('22 ')
        name, size, modified, media = listed(call(where, 'info', 'l/a b+c&d.txt')+b'more\t')[0][0]
        assert (name, size) == ('l/a b+c&d.txt', 5) and media == ('text/plain' if where is remote else 'text/plain; charset=utf-8') and (modified == MODIFIED*1000 if where is remote else abs(modified-now) < 600000)
        assert call(where, 'info', 'nothing', ok=False).startswith('2 ') and call(where, 'info', '../a', ok=False).startswith('22 ')
    # Names that other tools made and that this library refuses are left out, and paging goes past them.
    files['l/a/'] = files['l/a//x'] = (b'', None); pages, after = [], ''
    while True:
        found, after = listed(call(remote, 'list', 'l/', after, 1)); pages += [f[0] for f in found]
        if not after: break
    assert pages == order; del files['l/a/'], files['l/a//x']
    assert call(remote, 'list', '', '', 5, ok=False, S3_SECRET_ACCESS_KEY='wrong').startswith('13 ')

def check_folder(call, local, folder):
    data = Path(folder, 'data/files')
    # A folder is no file, and a file no folder.
    assert call(local, 'get', 'l/a', ok=False).startswith('2 ') and call(local, 'info', 'l/a', ok=False).startswith('2 ') and call(local, 'get', 'l/a.txt/x', ok=False).startswith('2 ')
    call(local, 'delete', 'l/a'); assert (data/'l/a/b.txt').exists(); call(local, 'delete', 'l/a.txt/x')
    assert 'a folder has this name' in call(local, 'put', 'l/a', '', ok=False) and 'a folder has this name' in call(local, 'put', 'l/a.txt/x', '', ok=False)
    assert 'too long' in call(local, 'put', 'y'*256, '', ok=False) and call(local, 'get', 'y'*256, ok=False).startswith('2 ')
    # What a process that died while saving left behind is not listed, nor are links.
    left = 'l/a.txt.tmp.'+'0a'*16; (data/left).write_bytes(b'half'); (data/'l/link').symlink_to('/etc/passwd'); (data/'l/loop').symlink_to('..')
    names = [f[0] for f in listed(call(local, 'list', 'l/', '', 1000))[0]]; assert left not in names and 'l/link' not in names and not any('loop' in n for n in names)
    assert call(local, 'put', left, '', ok=False).startswith('22 '); (data/left).unlink()
    assert not [p for p in data.rglob('*') if '.tmp.' in p.name] and (data/'l/a.txt').stat().st_mode & 0o777 == 0o600
    assert listed(call({'FOLDER': f'{folder}/none', 'KEY': ''}, 'list', '', '', 10)) == ([], '')
    # Files of more than 16 MiB, up to the limit.
    big = os.urandom(20 << 20); call(local, 'put', 'big', '', input=b'') ; (data/'big').write_bytes(big); assert call(local, 'get', 'big') == big and call(local, 'get', 'big', ok=False, LIMIT=str(len(big)-1)).startswith('27 ') and call(local, 'get', 'big', LIMIT=str(len(big))) == big
    # Readers see the old file or the new one, never a part of either.
    old, new = b'a'*3000000, b'b'*2000000; call(local, 'put', 'swap', '', input=old); stop = threading.Event(); wrong = []
    def read():
        while not stop.is_set():
            got = (data/'swap').read_bytes()
            if got not in (old, new): wrong.append(len(got))
    reader = threading.Thread(target=read); reader.start()
    for i in range(20): call(local, 'put', 'swap', '', input=new if i % 2 == 0 else old)
    stop.set(); reader.join(); assert not wrong
    parts = {'cat.JPG': 'cat.JPG', '../../etc/passwd': 'passwd', 'C:\\Users\\me\\my cat.png': 'my-cat.png', '..': 'file', '': 'file', '.htaccess': 'htaccess', 'a\nb\r\n.txt': 'a-b--.txt', 'été 日本.pdf': 'été-日本.pdf',
        '<script>.html': '-script-.html', 'x'*300+'.jpeg': 'x'*95+'.jpeg', '日'*200+'.txt': '日'*32+'.txt', 'a/': 'file', '%2e%2e%2fx': '-2e-2e-2fx', '"; rm -rf ~': '---rm--rf--'}
    for given, part in parts.items(): assert call(local, 'part', given).decode() == part, given

def check_answers(call, local, now):
    """What storage_answer replies to the links of a folder."""
    def ask(method, target, body=''):
        head, _, body = call(local, 'answer', method, target, body).partition(b'\r\n\r\n'); lines = head.decode().split('\r\n')
        return int(lines[0].split()[1]), {k.lower(): v for k, v in (line.split(': ', 1) for line in lines[1:])}, body
    link = lambda method, name: call(local, 'link', method, name, 60, now).decode()
    for name, media, open_ in (('w/cat 1.png', 'image/png', True), ('w/été+.pdf', 'application/pdf', True), ('w/x.html', 'application/octet-stream', False), ('w/x.svg', 'application/octet-stream', False), ('w/x', 'application/octet-stream', False)):
        call(local, 'put', name, 'text/html', input=b'<script>'); status, headers, body = ask('GET', link('GET', name))
        assert (status, body, headers['content-type']) == (200, b'<script>', media) and headers['x-content-type-options'] == 'nosniff', (name, headers)
        assert headers['content-disposition'] == ('inline' if open_ else 'attachment')+"; filename*=UTF-8''"+urllib.parse.quote(name[2:], safe='-_.~') and ('sandbox' in headers['content-security-policy']) == (media != 'application/pdf')
    good = link('GET', 'w/x.html'); assert ask('HEAD', good)[0] == 200 and ask('PUT', good, 'no')[0] == 403 and ask('POST', good)[0] == 403
    for bad in (good.replace('x.html', 'x.svg'), good[:-1]+('0' if good[-1] != '0' else '1'), good.split('?')[0], good.replace('/files/', '/other/'), good.replace('w/', 'w/%2e%2e/w/'), '/files/%ff'): assert ask('GET', bad)[0] == 403, bad
    assert ask('GET', link('GET', 'w/none'))[0] == 404 and ask('GET', call(local, 'link', 'GET', 'w/x.html', 60, now-120000).decode())[0] == 403
    assert ask('PUT', link('PUT', 'w/up.txt'), 'sent')[0] == 204 and call(local, 'get', 'w/up.txt') == b'sent'

def check_tls(call, remote, folder):
    """A certificate that no authority signed is refused before any signature is sent."""
    pem = Path(folder)/'tls.pem'
    made = subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost', '-keyout', pem, '-out', f'{pem}.crt'], capture_output=True) if shutil.which('openssl') else None
    if not made or made.returncode: return print('SKIP storage over TLS: no openssl')
    server = Server(('127.0.0.1', 0), Service); context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.load_cert_chain(f'{pem}.crt', pem)
    server.socket = context.wrap_socket(server.socket, server_side=True); threading.Thread(target=server.serve_forever, daemon=True).start()
    before = len(seen); answer = call(remote, 'get', 'a.txt', ok=False, S3_ENDPOINT=f'https://localhost:{server.server_port}'); assert 'certificate' in answer.lower() and len(seen) == before, answer
    server.shutdown()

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
        longest = 'é'*512; call(remote, 'put', longest, '', input=b'long'); assert files[longest][0] == b'long' and call(remote, 'get', longest) == b'long' and call(remote, 'put', longest+'x', '', ok=False).startswith('22 ')
        # Links to a folder are checked by the application.
        for name in names:
            path, query = call(local, 'link', 'GET', name, 60, now).decode().split('?'); q = dict(urllib.parse.parse_qsl(query)); assert urllib.parse.unquote(path) == '/files/'+name
            valid = lambda method='GET', n=name, e=q['expires'], s=q['signature'], t=now: call(local, 'check', method, n, e, s, t) == b'yes'
            assert valid() and valid(t=now+58000) and not valid(t=now+61000) and not valid('PUT') and not valid(n=name+'x') and not valid(e=str(int(q['expires'])+1)) and not valid(s='0'*64) and not valid(s='') and not valid(e='0'+q['expires'])
        # Trouble at the service is tried again; a refusal is not.
        failures[:] = [503, 429]; assert call(remote, 'get', names[0]) == files[names[0]][0] and not failures
        failures[:] = [503]*3; assert '503 (SlowDown)' in call(remote, 'get', names[0], ok=False)
        before = len(seen); assert call(remote, 'get', names[0], ok=False, S3_SECRET_ACCESS_KEY='wrong').startswith('13 ') and len(seen) == before+1
        assert call(remote, 'get', names[0], ok=False, S3_BUCKET='other') == '5 the storage service answered 404 (NoSuchBucket)\n' and call(remote, 'get', 'nothing', ok=False) == '2 no such file\n'
        # Settings that cannot work are reported before anything is sent.
        env = dict(remote, S3_SECRET_ACCESS_KEY=SECRET+'\n', S3_ENDPOINT=endpoint+'/ '); assert call(env, 'get', names[0]) == files[names[0]][0]
        for wrong in ({'S3_BUCKET': 'a b'}, {'S3_BUCKET': '..'}, {'S3_REGION': 'eu west'}, {'S3_ACCESS_KEY_ID': 'a\nb'}, {'S3_ENDPOINT': 'http://example.com'}, {'S3_ENDPOINT': ''}, {'S3_ENDPOINT': endpoint+'/x'}, {'S3_SECRET_ACCESS_KEY': ''}, {'S3_BUCKET': 'a/b'}): assert call(remote, 'get', 'a', ok=False, **wrong).startswith('1 ')
        check_lists(call, remote, local, folder, now)
        check_folder(call, local, folder)
        check_answers(call, local, now)
        check_tls(call, remote, folder)
        # Bun's client passes the same checks, reads our files, and signs the same links.
        bun = shutil.which('bun')
        if bun:
            script = f'''const c = new Bun.S3Client({{ endpoint: "{endpoint}", region: "{REGION}", bucket: "{BUCKET}", accessKeyId: "{ACCESS}", secretAccessKey: "{SECRET}" }});
              await c.write("from-bun.txt", "hi from bun"); console.log(await c.file("photos/9.bin").text()); console.log(c.presign("photos/9.bin", {{ expiresIn: 60, method: "GET" }}));
              const l = await c.list({{ prefix: "l/a", startAfter: "l/a.txt", maxKeys: 2 }}); console.log(JSON.stringify([l.isTruncated, l.contents.map(f => [f.key, f.size])]));'''
            call(remote, 'put', 'photos/9.bin', '', input=b'from neo')
            r = subprocess.run([bun, '-e', script], capture_output=True, text=True, env={k: v for k, v in os.environ.items() if 'proxy' not in k.lower()}); assert r.returncode == 0, r
            text, link, list_ = r.stdout.split('\n')[:3]; assert text == 'from neo' and call(remote, 'get', 'from-bun.txt') == b'hi from bun' and fetch(link) == (200, b'from neo')
            rows, more = listed(call(remote, 'list', 'l/a', 'l/a.txt', 2)); assert json.loads(list_) == [bool(more), [[f[0], f[1]] for f in rows]], (list_, rows)
            stamp = datetime.datetime.strptime(dict(urllib.parse.parse_qsl(link.split('?')[1]))['X-Amz-Date'], '%Y%m%dT%H%M%SZ').replace(tzinfo=datetime.timezone.utc)
            assert fetch(call(remote, 'link', 'GET', 'photos/9.bin', 60, int(stamp.timestamp()*1000)).decode()) == (200, b'from neo')
        print(f'PASS storage: {len(names)} names in a service and a folder, lists, temporary links and their answers, refusals, retries, atomic replacement'+(', Bun\'s S3 client' if bun else ''))

class StorageTest(unittest.TestCase):
    def test_storage(self): main()

if __name__ == '__main__': unittest.main()
