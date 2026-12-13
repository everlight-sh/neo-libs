"""The WebSocket server side against independent clients: one connection served
over a transport (plain and TLS), and a hub that serves many clients at once."""
import base64,hashlib,os,socket,ssl,subprocess,tempfile,time,unittest
from pathlib import Path
from support import compile
from tls_certificates import certificates

def exact(c,n):
    out=b''
    while len(out)<n:
        part=c.recv(n-len(out));assert part,'early EOF';out+=part
    return out
def send(c,op,payload=b'',fin=True,mask=True):
    key=os.urandom(4);n=len(payload)
    head=bytes([(128 if fin else 0)|op])+(bytes([(128 if mask else 0)|n]) if n<126 else bytes([(128 if mask else 0)|126])+n.to_bytes(2,'big') if n<65536 else bytes([(128 if mask else 0)|127])+n.to_bytes(8,'big'))
    c.sendall(head+(key+bytes(x^key[i%4] for i,x in enumerate(payload)) if mask else payload))
def receive(c):
    a,b=exact(c,2);assert a&128 and not b&128,'server frames are final and unmasked'
    size=b&127
    if size==126:size=int.from_bytes(exact(c,2),'big')
    elif size==127:size=int.from_bytes(exact(c,8),'big')
    return a&15,exact(c,size)
def head(c):
    raw=b''
    while b'\r\n\r\n' not in raw:
        part=c.recv(1);assert part,'early EOF';raw+=part
    return raw
def upgrade(c,path='/room',extra=b'',version=b'13'):
    key=base64.b64encode(os.urandom(16))
    c.sendall(b'GET '+path.encode()+b' HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: keep-alive, Upgrade\r\nSec-WebSocket-Key: '+key+b'\r\nSec-WebSocket-Version: '+version+b'\r\n'+extra+b'\r\n')
    answer=head(c)
    if answer.startswith(b'HTTP/1.1 101'):
        accept=base64.b64encode(hashlib.sha1(key+b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
        assert b'Sec-WebSocket-Accept: '+accept+b'\r\n' in answer,answer
    return answer

class Server:
    def __init__(self,binary,*args):
        self.process=subprocess.Popen([str(binary),*map(str,args)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        line=self.process.stdout.readline();assert line.startswith(b'port '),(line,self.process.stderr.read());self.port=int(line.split()[1])
    def connect(self):c=socket.create_connection(('127.0.0.1',self.port),timeout=8);c.settimeout(8);return c
    def finish(self):
        try:out,err=self.process.communicate(timeout=20)
        except subprocess.TimeoutExpired:self.process.kill();raise
        assert self.process.returncode==0,(self.process.returncode,out,err);return out

class WebSocketServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary=compile('tests/websocket_server.neo','websocket-server');cls.tmp=tempfile.TemporaryDirectory(prefix='neo-wss-');cls.certs=Path(cls.tmp.name);certificates(cls.certs)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def conversation(self,c):
        answer=upgrade(c,'/talk',b'Origin: https://app.example\r\nSec-WebSocket-Protocol: chat.v1, chat.v2\r\n')
        self.assertTrue(answer.startswith(b'HTTP/1.1 101'));self.assertIn(b'Sec-WebSocket-Protocol: chat.v2\r\n',answer)
        self.assertEqual(receive(c),(1,b'hello https://app.example'))
        send(c,1,b'one');self.assertEqual(receive(c),(1,b'echo one'))
        send(c,9,b'beat');self.assertEqual(receive(c),(10,b'beat'))
        send(c,1,b'tw',fin=False);send(c,0,b'o');self.assertEqual(receive(c),(1,b'echo two'))
        big=b'x'*70000;send(c,2,big)
        send(c,8,b'\x03\xe8');self.assertEqual(receive(c),(8,b'\x03\xe8'))
    def test_one_connection_plain(self):
        server=Server(self.binary,'one','plain')
        with server.connect() as c:self.conversation(c)
        self.assertEqual(server.finish(),b'protocol chat.v2\nmessage one\nmessage two\nmessage '+b'x'*70000+b'\nclosed\nserver OK\n')
    def test_one_connection_tls(self):
        server=Server(self.binary,'one','tls',self.certs/'ec-leaf.pem',self.certs/'ec-leaf.key')
        context=ssl.create_default_context(cafile=str(self.certs/'ec-ca.pem'));context.minimum_version=ssl.TLSVersion.TLSv1_3
        with server.connect() as raw,context.wrap_socket(raw,server_hostname='localhost') as c:self.conversation(c)
        self.assertEqual(server.finish(),b'protocol chat.v2\nmessage one\nmessage two\nmessage '+b'x'*70000+b'\nclosed\nserver OK\n')
    def test_one_connection_refusals(self):
        server=Server(self.binary,'one','plain')
        with server.connect() as c:self.assertTrue(upgrade(c,'/elsewhere').startswith(b'HTTP/1.1 404 '))
        self.assertEqual(server.finish(),b'not found\nserver OK\n')
        server=Server(self.binary,'one','plain')
        with server.connect() as c:
            c.sendall(b'GET /talk HTTP/1.1\r\nHost: localhost\r\n\r\n');self.assertTrue(head(c).startswith(b'HTTP/1.1 400 '))
        self.assertEqual(server.finish(),b'refused\nserver OK\n')
        server=Server(self.binary,'one','plain')
        with server.connect() as c:
            self.assertTrue(upgrade(c,'/talk').startswith(b'HTTP/1.1 101'));self.assertEqual(receive(c),(1,b'hello '))
            send(c,1,b'unmasked',mask=False)
        self.assertEqual(server.finish(),b'protocol none\nerror 71\nserver OK\n')
    def test_hub_many_clients(self):
        # Clients 1-3 talk; 4 is not a WebSocket request; 5 offers the wrong version; 6 never
        # finishes its handshake; 7 vanishes without a close; 8 breaks the protocol.
        server=Server(self.binary,'hub',5);a,b,c=server.connect(),server.connect(),server.connect()
        for i,(peer,path) in enumerate([(a,'/room'),(b,'/room?x=1'),(c,'/other')],1):
            self.assertTrue(upgrade(peer,path).startswith(b'HTTP/1.1 101'));self.assertEqual(receive(peer),(1,('welcome %d %s'%(i,path)).encode()))
        send(a,1,b'hi all')
        for peer in (a,b,c):self.assertEqual(receive(peer),(1,b'1: hi all'))
        send(b,9,b'p');self.assertEqual(receive(b),(10,b'p'))
        blob=os.urandom(200000);send(c,2,blob);self.assertEqual(receive(c),(2,blob))
        # A message that arrives a byte at a time while others talk.
        raw=bytes([129,128|5])+b'\0\0\0\0'+b'split'
        for i,byte in enumerate(raw):
            b.sendall(bytes([byte]))
            if i==3:send(a,1,b'meanwhile')
        for peer in (a,b,c):self.assertEqual(receive(peer),(1,b'1: meanwhile'))
        for peer in (a,b,c):self.assertEqual(receive(peer),(1,b'2: split'))
        with server.connect() as d:
            d.sendall(b'GET / HTTP/1.1\r\nHost: localhost\r\n\r\n');self.assertTrue(head(d).startswith(b'HTTP/1.1 400 '));self.assertEqual(d.recv(1),b'')
        with server.connect() as d:
            answer=upgrade(d,version=b'8');self.assertTrue(answer.startswith(b'HTTP/1.1 426 '));self.assertIn(b'Sec-WebSocket-Version: 13\r\n',answer)
        idle=server.connect();idle.sendall(b'GET /room HTTP/1.1\r\n');started=time.time()
        self.assertEqual(idle.recv(1),b'');self.assertLess(time.time()-started,4);idle.close()
        d=server.connect();self.assertTrue(upgrade(d).startswith(b'HTTP/1.1 101'));self.assertEqual(receive(d),(1,b'welcome 7 /room'));d.close()
        d=server.connect();self.assertTrue(upgrade(d).startswith(b'HTTP/1.1 101'));self.assertEqual(receive(d),(1,b'welcome 8 /room'))
        send(d,1,b'not masked',mask=False);self.assertEqual(receive(d),(8,b'\x03\xea'));d.close()
        # The server closes 1 on "bye"; 2 closes itself; 3 goes away.
        send(a,1,b'bye');self.assertEqual(receive(a),(8,b'\x03\xe8'));send(a,8,b'\x03\xe8');self.assertEqual(a.recv(1),b'');a.close()
        send(b,8,b'\x03\xe9gone');self.assertEqual(receive(b),(8,b'\x03\xe9gone'));self.assertEqual(b.recv(1),b'');b.close()
        c.close();out=server.finish().decode().splitlines()
        self.assertEqual(out[:3],['open 1 /room','open 2 /room?x=1','open 3 /other'])
        self.assertEqual(sorted(out[3:-2]),sorted(['open 7 /room','closed 7 1006','open 8 /room','closed 8 1006','closed 1 1000','closed 2 1001','closed 3 1006']))
        self.assertEqual(out[-2:],['left 5 connected 0','server OK'])
    def test_hub_mask_boundaries(self):
        server=Server(self.binary,'hub',1)
        with server.connect() as peer:
            self.assertTrue(upgrade(peer).startswith(b'HTTP/1.1 101'))
            self.assertEqual(receive(peer),(1,b'welcome 1 /room'))
            for size in [*range(10),31,32,33,63,64,65,125,126,127,4096,8191,8192,8193,65535,65536]:
                data=bytes(i%251 for i in range(size))
                send(peer,2,data)
                self.assertEqual(receive(peer),(2,data))
            send(peer,2,b'part',False)
            send(peer,0,b'two')
            self.assertEqual(receive(peer),(2,b'parttwo'))
            send(peer,8,b'\x03\xe8')
            self.assertEqual(receive(peer),(8,b'\x03\xe8'))
        server.finish()
    def test_hub_slow_client_is_closed(self):
        server=Server(self.binary,'hub',2);slow,fast=server.connect(),server.connect()
        slow.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,4096)
        for i,peer in enumerate((slow,fast),1):
            self.assertTrue(upgrade(peer).startswith(b'HTTP/1.1 101'));self.assertEqual(receive(peer),(1,b'welcome %d /room'%i))
        # The slow client reads nothing while the fast one fills the room.
        text=b'y'*60000
        for _ in range(120):
            send(fast,1,text);self.assertEqual(receive(fast),(1,b'2: '+text))
        send(fast,1,b'bye');self.assertEqual(receive(fast),(8,b'\x03\xe8'));send(fast,8,b'\x03\xe8');fast.close()
        got=[]
        try:
            while True:
                frame=receive(slow);got.append(frame)
                if frame[0]==8:break
        except AssertionError:pass
        slow.close();out=server.finish().decode().splitlines()
        self.assertTrue(got and all(f==(1,b'2: '+text) for f in got[:-1]));self.assertLess(len(got),120)
        self.assertEqual(out[-2:],['left 2 connected 0','server OK'])

if __name__=='__main__':unittest.main()
