"""MCP over Streamable HTTP against an independent server: JSON and event-stream
answers, a ping from the server inside a stream, session ids, the protocol
version header, expiry, credentials, and the same over TLS."""
import json,queue,socket,ssl,tempfile,threading,time,traceback,unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from support import compile,run
from tls_certificates import certificates

class Server:
    def __init__(self,context=None,token=None):
        self.sessions=set();self.issued=0;self.log=[];self.errors=[];self.pongs=queue.Queue();self.token=token;owner=self
        class Handler(BaseHTTPRequestHandler):
            protocol_version='HTTP/1.1'
            def log_message(self,*a):pass
            def reply(self,status,body=b'',kind=None,extra=()):
                self.send_response(status)
                if kind:self.send_header('Content-Type',kind)
                self.send_header('Content-Length',str(len(body)))
                for k,v in extra:self.send_header(k,v)
                self.end_headers();self.wfile.write(body)
            def json(self,obj,extra=()):self.reply(200,json.dumps(obj,separators=(',',':')).encode(),'application/json',extra)
            def event(self,obj):
                data=('event: message\ndata: '+json.dumps(obj,separators=(',',':'))+'\n\n').encode()
                self.wfile.write(hex(len(data))[2:].encode()+b'\r\n'+data+b'\r\n');self.wfile.flush()
            def stream(self):
                self.send_response(200);self.send_header('Content-Type','text/event-stream');self.send_header('Transfer-Encoding','chunked');self.end_headers()
            def do_GET(self):
                assert self.headers.get("Last-Event-ID")=="evt-1"
                assert self.headers.get("Mcp-Session-Id") in owner.sessions
                assert self.headers.get("Accept")=="text/event-stream"
                if owner.token:assert self.headers.get("Authorization")=="Bearer "+owner.token
                owner.log.append("resume")
                self.stream()
                self.event(dict(jsonrpc="2.0",id=owner.resume_id,result={"tools":[{"name":"add","inputSchema":{"type":"object"}}]}))
                self.wfile.write(b'0\r\n\r\n')
            def do_DELETE(self):
                sid=self.headers.get('Mcp-Session-Id');owner.log.append('DELETE '+('known' if sid in owner.sessions else 'unknown'))
                owner.sessions.discard(sid);self.reply(200)
            def do_POST(self):
                try:self.post()
                except Exception:owner.errors.append(traceback.format_exc());raise
            def post(self):
                body=self.rfile.read(int(self.headers.get('Content-Length','0')));message=json.loads(body)
                if owner.token and self.headers.get('Authorization')!='Bearer '+owner.token:return self.reply(401)
                assert self.headers.get('Content-Type')=='application/json'
                accept=self.headers.get('Accept','');assert 'application/json' in accept and 'text/event-stream' in accept
                sid=self.headers.get('Mcp-Session-Id');method=message.get('method')
                if method is None:
                    # The client's answer to a request of ours.
                    assert sid in owner.sessions
                    if 'error' in message:
                        assert message['id']=='srv-2' and message['error']['code']==-32601;owner.log.append('refused '+message['id'])
                    else:
                        assert message.get('result')=={};owner.pongs.put(message['id'])
                    return self.reply(202)
                if method=='initialize':
                    assert sid is None and self.headers.get('MCP-Protocol-Version') is None
                    assert message['params']['protocolVersion']=='2025-06-18'
                    owner.issued+=1;new='session-%d'%owner.issued;owner.sessions.add(new);owner.log.append('initialize')
                    return self.json({'jsonrpc':'2.0','id':message['id'],'result':{'protocolVersion':'2025-06-18','capabilities':{'tools':{}},'serverInfo':{'name':'peer','version':'1'}}},[('Mcp-Session-Id',new)])
                if sid is None:return self.reply(400,b'no session')
                if sid not in owner.sessions:return self.reply(404)
                assert self.headers.get('MCP-Protocol-Version')=='2025-06-18'
                if method=='notifications/initialized':owner.log.append('initialized');return self.reply(202)
                rid=message['id'];ok=lambda result:{'jsonrpc':'2.0','id':rid,'result':result}
                if method=='ping':return self.json(ok({}))
                if method=='tools/list' and owner.issued==1:
                    owner.log.append('tools/list')
                    owner.resume_id=rid
                    return self.reply(200,b'id: evt-1\ndata: {"jsonrpc":"2.0","method":"notifications/message","params":{}}\n\n','text/event-stream')
                if method=='tools/list':owner.log.append('tools/list');return self.json(ok({'tools':[{'name':'add','inputSchema':{'type':'object'}}]}))
                assert method=='tools/call';name=message['params']['name'];owner.log.append('call '+name)
                text=lambda t:{'content':[{'type':'text','text':t}],'isError':False}
                if name=='add':
                    # An event stream: a notification, then the response; the stream ends.
                    a=message['params']['arguments'];self.stream()
                    self.event({'jsonrpc':'2.0','method':'notifications/message','params':{'level':'info','data':'adding'}})
                    self.event(ok(text(str(a['a']+a['b']))));self.wfile.write(b'0\r\n\r\n');return
                if name=='slow':
                    # A ping the client must answer on another connection before the response comes.
                    self.stream();self.event({'jsonrpc':'2.0','method':'notifications/progress','params':{'progress':1}})
                    self.event({'jsonrpc':'2.0','id':'srv-1','method':'ping'})
                    got=owner.pongs.get(timeout=5);assert got=='srv-1',got
                    self.event({'jsonrpc':'2.0','id':'srv-2','method':'sampling/createMessage','params':{}})
                    self.event(ok(text('pong seen')));self.wfile.write(b'0\r\n\r\n');return
                if name=='held':
                    # The response arrives but the server leaves the stream open.
                    self.stream();self.event(ok(text('early')));self.close_connection=True
                    owner.held.wait(5);return
                if name=='missing':return self.json({'jsonrpc':'2.0','id':rid,'error':{'code':-32602,'message':'unknown tool'}})
                if name=='batch':return self.json([{'jsonrpc':'2.0','method':'notifications/message','params':{'level':'info','data':'batched'}},ok(text('from a batch'))])
                if name=='expire':owner.sessions.discard(sid);return self.reply(404)
                raise AssertionError(name)
        self.held=threading.Event()
        self.httpd=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.httpd.daemon_threads=True
        if context:self.httpd.socket=context.wrap_socket(self.httpd.socket,server_side=True)
        self.port=self.httpd.server_address[1];self.thread=threading.Thread(target=self.httpd.serve_forever,daemon=True);self.thread.start()
    def close(self):self.held.set();self.httpd.shutdown();self.httpd.server_close();self.thread.join(5)

EXPECTED=b'''early: error 22 status=0
initialize: ok session=issued
tools/list: ok {"tools":[{"name":"add","inputSchema":{"type":"object"}}]}
add: ok {"content":[{"type":"text","text":"42"}],"isError":false}
notifications with add: 2
slow: ok {"content":[{"type":"text","text":"pong seen"}],"isError":false}
notifications with slow: 1
held stream: ok {"content":[{"type":"text","text":"early"}],"isError":false}
missing: error 5 status=200 rpc={"code":-32602,"message":"unknown tool"}
ping: ok {}
batch: ok {"content":[{"type":"text","text":"from a batch"}],"isError":false}
expired: error 2 status=404
after expiry: error 22 status=0
initialize again: ok
tools/list again: ok {"tools":[{"name":"add","inputSchema":{"type":"object"}}]}
session after close: none connections=%d
MCP HTTP OK
'''
LOG=['initialize','initialized','tools/list','resume','call add','call slow','refused srv-2','call held','call missing','call batch','call expire','initialize','initialized','tools/list','DELETE known']

class MCPHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary=compile('tests/mcp_http.neo','mcp-http');cls.tmp=tempfile.TemporaryDirectory(prefix='neo-mcp-');cls.certs=Path(cls.tmp.name);certificates(cls.certs)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def exercise(self,server,url,*args):
        started=time.time()
        try:out=run(self.binary,url,*args,timeout=30)
        finally:server.close()
        self.assertEqual(server.errors,[]);self.assertLess(time.time()-started,5);return out
    def test_streamable_http(self):
        server=Server();out=self.exercise(server,'http://127.0.0.1:%d/mcp'%server.port)
        # One kept connection, replaced after the stream that was left open and after
        # the expired session; the two answers to the server travel on their own.
        self.assertEqual(out,EXPECTED%3);self.assertEqual(server.log,LOG)
    def test_streamable_http_over_tls(self):
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.minimum_version=ssl.TLSVersion.TLSv1_3
        context.load_cert_chain(str(self.certs/'leaf.pem'),str(self.certs/'leaf.key'))
        server=Server(context);out=self.exercise(server,'https://localhost:%d/mcp'%server.port,self.certs/'ca.der')
        self.assertEqual(out,EXPECTED%3);self.assertEqual(server.log,LOG)
    def test_credentials(self):
        server=Server(token='s3cret');out=self.exercise(server,'http://127.0.0.1:%d/mcp'%server.port,'','wrong')
        self.assertEqual(out,b'early: error 22 status=0\ninitialize: error 13 status=401\nMCP HTTP OK\n')
        server=Server(token='s3cret');out=self.exercise(server,'http://127.0.0.1:%d/mcp'%server.port,'','s3cret')
        self.assertEqual(out,EXPECTED%3)

if __name__=='__main__':unittest.main()
