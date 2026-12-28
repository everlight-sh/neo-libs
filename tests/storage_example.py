"""Makes the application of storage/README.md from the text of that file and
tries it over HTTP. Needs neo with the web, db and storage extensions installed or in
its catalog: set NEO_CATALOG and NEO_EXTENSIONS to try a bundle that is not
published. test_storage.py tests the library itself."""
import http.client, os, re, shutil, signal, socket, subprocess, sys, tempfile, time, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = re.findall(r'`(app/[^`]+)`[^`]*:\n\n```\w+\n(.*?)```\n', (ROOT/'storage/README.md').read_text(), re.S)

class Browser:
    def __init__(self, port): self.port, self.origin, self.cookie = port, f'http://127.0.0.1:{port}', None
    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20); headers = {k.replace('_', '-'): v for k, v in headers.items()}
        if self.cookie: headers['Cookie'] = self.cookie
        if body is not None: headers.setdefault('Origin', self.origin)
        c.request(method, path, body, headers); r = c.getresponse(); data = r.read()
        if r.getheader('Set-Cookie'): self.cookie = r.getheader('Set-Cookie').split(';')[0]
        return r.status, r, data
    def join(self, name):
        form = urllib.parse.urlencode({'name': name, 'password': 'long enough', 'action': 'create'})
        status, r, data = self.ask('POST', '/login/check', form, Content_Type='application/x-www-form-urlencoded'); assert (status, r.getheader('Location')) == (303, '/'), (status, data)
    def page(self): status, _, data = self.ask('GET', '/uploads'); assert status == 200, status; return data.decode()
    def files(self): return re.findall(r'<a href="([^"]+)">([^<]*)</a> (\d+) bytes, <a href="([^"]+)">', self.page())
    def upload(self, filename, data, csrf=None, **headers):
        csrf = re.search(r'name="_csrf" value="([^"]+)"', self.page())[1] if csrf is None else csrf; b = 'xXxBoundaryxXx'
        body = f'--{b}\r\nContent-Disposition: form-data; name="_csrf"\r\n\r\n{csrf}\r\n--{b}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: text/html\r\n\r\n'.encode()+data+f'\r\n--{b}--\r\n'.encode()
        status, r, _ = self.ask('POST', '/uploads/save', body, Content_Type=f'multipart/form-data; boundary={b}', **headers); return status, r.getheader('Location')

def main():
    neo = os.environ.get('NEO') or shutil.which('neo'); assert len(FILES) == 13, [f[0] for f in FILES]
    with tempfile.TemporaryDirectory() as folder:
        app = Path(folder)/'notes'
        for command, place in ((['init', '--web', 'notes'], folder), (['add', 'storage'], app)): subprocess.run([neo, *command], cwd=place, check=True, stdout=subprocess.DEVNULL)
        for name, text in FILES: (app/name).parent.mkdir(parents=True, exist_ok=True); (app/name).write_text(text)
        subprocess.run([neo, 'build'], cwd=app, check=True, stdout=subprocess.DEVNULL)
        with socket.socket() as s: s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
        def start(**more): return subprocess.Popen([app/'.web/build/server', str(port)], cwd=app, env={**os.environ, **more}, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        # A server whose storage cannot work does not start.
        broken = start(S3_BUCKET='b'); assert broken.wait(20) != 0 and b'the storage endpoint is not an address' in broken.stderr.read()
        server = start()
        try:
            for _ in range(200):
                try: socket.create_connection(('127.0.0.1', port), 1).close(); break
                except OSError: time.sleep(0.05)
            tried(Browser(port), Browser(port), Browser(port), app, neo)
        finally: os.killpg(server.pid, signal.SIGTERM); server.wait(20)

def tried(ada, eve, guest, app, neo):
    stored = lambda: sorted(p.relative_to(app/'data/files') for p in (app/'data/files').rglob('*') if p.is_file())
    assert guest.ask('GET', '/uploads')[0] == 303 and guest.upload('a.txt', b'x', csrf='')[1] == '/login'
    ada.join('../../ada'); eve.join('eve')
    picture = b'\x89PNG\r\n\x1a\n'+bytes(range(256))*4000
    assert ada.upload('my cat é.png', picture) == (303, '/uploads')
    (link, name, size, share), = ada.files(); assert (name, int(size)) == ('my-cat-é.png', len(picture))
    status, r, data = ada.ask('GET', link); assert (status, data, r.getheader('Content-Type')) == (200, picture, 'image/png') and r.getheader('Content-Disposition') == "inline; filename*=UTF-8''my-cat-%C3%A9.png"
    # Hostile names and contents: everything stays in the user's folder, and a page is downloaded.
    page = b'<script>alert(1)</script>'
    for given, kept in (('../../../../tmp/evil.html', 'evil.html'), ('..\\..\\evil.svg', None), ('.htaccess', 'htaccess'), ('/etc/passwd', 'passwd'), ('<img src=x onerror=alert(1)>.html', '-img-src-x-onerror-alert-1--.html'), ('x'*400+'.txt', 'x'*96+'.txt')):
        before = stored(); status, where = ada.upload(given, page); assert status == 303, given
        if kept is None: assert where == '/uploads?problem=file' and stored() == before; continue
        assert where == '/uploads' and len(stored()) == len(before)+1 and len({p.parts[0] for p in stored()}) == 1 and all(len(p.parts) == 3 for p in stored()), (given, stored())
        found = [f for f in ada.files() if f[1] == kept]; assert found, (kept, ada.files())
        status, r, data = ada.ask('GET', found[0][0]); assert (status, data) == (200, page) and r.getheader('X-Content-Type-Options') == 'nosniff'
        if kept.endswith('.html'): assert r.getheader('Content-Disposition').startswith('attachment;') and r.getheader('Content-Type') == 'application/octet-stream'
    # Too large for the application, exactly large enough, and too large for the server.
    before = stored(); assert ada.upload('big.bin', b'x'*(5*1024*1024+1)) == (303, '/uploads?problem=large') and 'larger than 5 MiB' in ada.ask('GET', '/uploads?problem=large')[2].decode() and stored() == before
    assert ada.upload('fits.bin', b'x'*(5*1024*1024)) == (303, '/uploads')
    before = stored()
    try: status = ada.upload('huge.bin', b'x'*(20*1024*1024))[0]
    except (BrokenPipeError, ConnectionResetError): status = 413 # it answered and closed before everything was sent
    assert status == 413 and stored() == before and ada.ask('GET', '/uploads')[0] == 200
    # Forged forms, and another user's files.
    assert ada.upload('a.txt', b'x', csrf='wrong')[0] == 403 and ada.upload('a.txt', b'x', Origin='https://evil.example')[0] == 403 and ada.upload('', b'')[1] == '/uploads?problem=file' and stored() == before
    assert eve.files() == [] and eve.ask('GET', link)[0] == 404 and guest.ask('GET', link)[0] == 303
    owner = stored()[0].parts[0]; file = link.split('name=')[1]
    for name in (f'../{owner}/{file}', f'x/../../{owner}/{file}', f'..%2F{owner}%2F{file}', '../../session.key', '..%5C..%5Csession.key', '', '.'): assert eve.ask('GET', '/uploads/open?name='+name)[0] == 404, name
    # A shared address works for anyone until it is changed.
    status, _, address = ada.ask('GET', share); address = address.decode(); assert status == 200 and address.startswith(ada.origin+'/files/')
    path = address[len(ada.origin):]; status, r, data = guest.ask('GET', path); assert (status, data) == (200, picture), (status, path)
    assert guest.ask('HEAD', path)[0] == 200 and guest.ask('GET', path[:-1]+('0' if path[-1] != '0' else '1'))[0] == 403 and guest.ask('GET', path.replace('expires=', 'expires=9'))[0] == 403 and guest.ask('GET', path.split('?')[0])[0] == 403 and guest.ask('PUT', path, b'x')[0] in (403, 405)
    # The command sees the same files and signs the same links.
    run = lambda *a: subprocess.run([neo, 'storage', *a], cwd=app, capture_output=True, text=True, check=True).stdout
    assert len(run('list').splitlines()) == len(stored()) and 'The storage works.' in run('check')
    status, _, data = guest.ask('GET', run('link', str(stored()[0]), '60').strip()); assert status == 200
    print(f'PASS storage example: {len(FILES)} files of the README, uploads, hostile names, limits, forged forms, other users, shared addresses, neo storage')

if __name__ == '__main__': main()
