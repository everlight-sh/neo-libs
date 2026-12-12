"""The Redis client against an independent peer that speaks RESP2 and RESP3,
keeps a small store, and sends some replies in awkward pieces; and against a
real redis-server or valkey-server when one is on PATH."""
import shutil,socket,subprocess,tempfile,threading,time,unittest
from support import compile,run

def bulk(value):return b'$-1\r\n' if value is None else b'$%d\r\n%s\r\n'%(len(value),value)
def array(items):return b'*%d\r\n'%len(items)+b''.join(items)
class Peer:
    """One connection. Commands arrive as RESP arrays of bulk strings."""
    def __init__(self):
        self.listener=socket.socket();self.listener.bind(('127.0.0.1',0));self.listener.listen();self.port=self.listener.getsockname()[1]
        self.errors=[];self.commands=[];self.thread=threading.Thread(target=self.serve,daemon=True);self.thread.start()
    def serve(self):
        try:
            c,_=self.listener.accept()
            with c:
                c.settimeout(15);self.talk(c)
        except Exception as error:self.errors.append(error)
        finally:self.listener.close()
    def read(self,c,buffer):
        def line():
            nonlocal buffer
            while b'\r\n' not in buffer:
                part=c.recv(65536)
                if not part:raise EOFError
                buffer+=part
            text,buffer=buffer.split(b'\r\n',1);return text
        head=line()
        assert head[:1]==b'*',head
        out=[]
        for _ in range(int(head[1:])):
            size=line();assert size[:1]==b'$',size;n=int(size[1:])
            while len(buffer)<n+2:
                part=c.recv(65536);assert part;buffer+=part
            assert buffer[n:n+2]==b'\r\n';out.append(buffer[:n]);buffer=buffer[n+2:]
        return out,buffer
    def talk(self,c):
        store={};hashes={};authed=False;resp3=False;buffer=b''
        while True:
            try:command,buffer=self.read(c,buffer)
            except EOFError:return
            self.commands.append(command);name=command[0].upper();a=command[1:]
            if name==b'PING':c.sendall(b'+PONG\r\n')
            elif name==b'AUTH':
                authed=a==[b'app',b'secret'];c.sendall(b'+OK\r\n' if authed else b'-WRONGPASS invalid username-password pair\r\n')
            elif not authed:c.sendall(b'-NOAUTH Authentication required.\r\n')
            elif name==b'SET':
                if b'NX' in a[2:] and a[0] in store:c.sendall(b'$-1\r\n')
                else:store[a[0]]=a[1];c.sendall(b'+OK\r\n')
            elif name==b'GET':c.sendall(bulk(store.get(a[0])))
            elif name==b'INCRBY':
                value=int(store.get(a[0],b'0'))+int(a[1]);store[a[0]]=b'%d'%value;c.sendall(b':%d\r\n'%value)
            elif name==b'HSET':hashes.setdefault(a[0],{})[a[1]]=a[2];c.sendall(b':1\r\n')
            elif name==b'HGETALL':c.sendall(array([bulk(x) for pair in hashes.get(a[0],{}).items() for x in pair]))
            elif name==b'SENTINEL':
                assert a==[b'get-master-addr-by-name',b'cache']
                c.sendall(array([bulk(b'127.0.0.1'),bulk(b'6380')]))
            elif name==b'HELLO':
                resp3=a==[b'3'];c.sendall(b'%3\r\n$6\r\nserver\r\n$4\r\npeer\r\n$5\r\nproto\r\n:3\r\n$4\r\nmode\r\n$10\r\nstandalone\r\n')
            elif name==b'SUBSCRIBE':
                assert resp3
                c.sendall(b'>3\r\n$9\r\nsubscribe\r\n'+bulk(a[0])+b':1\r\n')
                c.sendall(b'>3\r\n$7\r\nmessage\r\n'+bulk(a[0])+bulk(b'one')+b'>3\r\n$7\r\nmessage\r\n'+bulk(a[0])+bulk(b'two'))
            elif name==b'TEST' and a==[b'nested']:
                wire=array([b':1\r\n',b'+two\r\n',array([b':3\r\n',array([bulk(b''),bulk(b'deep\r\n')])]),b'*-1\r\n'])
                for at in range(len(wire)):c.sendall(wire[at:at+1]);time.sleep(0.0005)
            elif name==b'TEST' and a==[b'big']:
                wire=bulk(b'a'+b'm'*2999998+b'z')
                for at in range(0,len(wire),50001):c.sendall(wire[at:at+50001])
            elif name==b'TEST' and a==[b'resp3']:c.sendall(b'*6\r\n#t\r\n,3.25\r\n_\r\n~2\r\n:1\r\n:2\r\n(12345678901234567890\r\n=8\r\ntxt:note\r\n')
            elif name==b'TEST' and a==[b'garbage']:c.sendall(b'?what\r\n')
            else:c.sendall(b'-ERR unknown command\r\n')

class RedisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.binary=compile('tests/redis_client.neo','redis-client')
    def test_peer_conversation(self):
        peer=Peer();out=run(self.binary,peer.port,timeout=40);peer.thread.join(5)
        self.assertEqual(out,b'redis OK\n');self.assertEqual(peer.errors,[])
        names=[c[0] for c in peer.commands]
        self.assertEqual(names[:4],[b'PING',b'GET',b'AUTH',b'SET']);self.assertEqual(peer.commands[3][1],b'k\r\n1')
        # Nothing was sent after the reply that was not RESP.
        self.assertEqual(peer.commands[-1],[b'TEST',b'garbage'])
    @unittest.skipUnless(shutil.which('redis-server') or shutil.which('valkey-server'),'no redis-server or valkey-server on PATH')
    def test_real_server(self):
        live=compile('tests/redis_live.neo','redis-live')
        server=shutil.which('redis-server') or shutil.which('valkey-server')
        with socket.socket() as probe:probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        with tempfile.TemporaryDirectory(prefix='neo-redis-') as home:
            process=subprocess.Popen([server,'--port',str(port),'--bind','127.0.0.1','--save','','--dir',home],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                for _ in range(100):
                    try:socket.create_connection(('127.0.0.1',port),timeout=0.2).close();break
                    except OSError:time.sleep(0.05)
                self.assertEqual(run(live,port,timeout=40),b'redis live OK\n')
            finally:process.terminate();process.wait(10)

if __name__=='__main__':unittest.main()
