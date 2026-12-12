"""Independent, local HTTP/2 peer. No credentials or external service."""
import unittest
from support import compile,run
from test_network import peer
from test_providers_more import sse,MESSAGE

def frame(kind,flags,sid,body=b''):
    return len(body).to_bytes(3,'big')+bytes((kind,flags))+sid.to_bytes(4,'big')+body

def exactly(c,n):
    data=b''
    while len(data)<n:
        part=c.recv(n-len(data))
        if not part: raise EOFError('unexpected EOF')
        data+=part
    return data

class H2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client=compile('tests/provider_h2.neo','provider-h2')

    def drive(self,which,answers):
        def serve(c,stop):
            self.assertEqual(exactly(c,24),b'PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n')
            c.sendall(frame(4,0,0))
            for i,answer in enumerate(answers):
                stream=2*i+1
                seen=False
                body=b''
                while True:
                    h=exactly(c,9)
                    block=exactly(c,int.from_bytes(h[:3],'big'))
                    if h[3] not in (0,1): continue
                    self.assertEqual(int.from_bytes(h[5:],'big'),stream)
                    if h[3]==1: seen=True
                    else: body+=block
                    if h[4]&1: break
                self.assertTrue(seen)
                self.assertEqual(body,b'{}')
                status,payload=answer
                if status=='reset':
                    c.sendall(frame(3,0,stream,b'\0\0\0\x07'))
                    continue
                # Static table :status 200, or literal :status 429, and
                # a literal value for the indexed content-type name.
                hdr=b'\x88' if status!=429 else b'\x08\x03429'
                mime=b'text/plain' if status=='mime' else b'text/event-stream'
                c.sendall(frame(1,4,stream,hdr+b'\x0f\x10'+bytes([len(mime)])+mime))
                for j in range(0,len(payload),13):
                    c.sendall(frame(0,0,stream,payload[j:j+13]))
                c.sendall(frame(0,1,stream))
            # Drain connection-level flow-control frames before closing. A
            # close with unread data can reset the socket before END_STREAM.
            while c.recv(4096):
                pass
        with peer(serve) as port:
            return run(self.client,port,which,len(answers)).decode().splitlines()

    def test_chat_reuse_and_refusal(self):
        chat=sse([{'id':'one','choices':[{'index':0,'delta':{'content':'ok'},'finish_reason':'stop'}]},'[DONE]'],False)
        out=self.drive(3,[(200,chat),(429,b'x'*5000),(200,chat)])
        self.assertEqual(out[0],'created= text=ok completed=stop ok')
        self.assertEqual(out[2],out[0])
        self.assertEqual(out[1],'error 429 provider rejected request or did not return SSE: '+'x'*4096)

    def test_messages(self):
        body=sse([MESSAGE[0],MESSAGE[8],MESSAGE[9],MESSAGE[10],MESSAGE[11],{'type':'message_delta','delta':{'stop_reason':'end_turn'}},{'type':'message_stop'}])
        self.assertEqual(self.drive(2,[(200,body)]),['created= text=Let me  text=check — “now”. item_done= completed=end_turn ok'])

    def test_responses(self):
        events=[{'type':'response.created','response':{'id':'r'},'sequence_number':0},
                {'type':'response.output_text.delta','sequence_number':1,'delta':'hi'},
                {'type':'response.completed','response':{'id':'r','status':'completed'},'sequence_number':2}]
        self.assertEqual(self.drive(1,[(200,sse(events))]),['created= text=hi completed= ok'])

    def test_truncated_wrong_mime_and_reset(self):
        out=self.drive(3,[(200,b''),('mime',b'no'),('reset',b'')])
        self.assertEqual(out[0],'error 5 truncated provider stream')
        self.assertTrue(out[1].startswith('error 200 '),out)
        self.assertTrue(out[2].startswith('error '),out)

class H2TLS(unittest.TestCase):
    def test_verified_multiplexed_requests_and_alpn_refusal(self):
        import ssl, tempfile
        from pathlib import Path
        from tls_certificates import certificates

        binary=compile('tests/provider_h2_tls.neo','provider-h2-tls')
        def serve(c,stop):
            self.assertEqual(c.selected_alpn_protocol(),'h2')
            self.assertEqual(exactly(c,24),b'PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n')
            c.sendall(frame(4,0,0))
            requests={1:b'',3:b''}
            done=set()
            while len(done)<2:
                h=exactly(c,9)
                data=exactly(c,int.from_bytes(h[:3],'big'))
                if h[3] not in (0,1):continue
                sid=int.from_bytes(h[5:],'big')
                if h[3]==0:requests[sid]+=data
                if h[4]&1:done.add(sid)
            self.assertEqual(requests,{1:b'{}',3:b'{}'})
            replies={}
            for sid,word in ((1,'first'),(3,'second')):
                c.sendall(frame(1,4,sid,b'\x88\x0f\x10\x11text/event-stream'))
                replies[sid]=sse([{'id':word,'choices':[{'index':0,'delta':{'content':word},
                                                          'finish_reason':'stop'}]},'[DONE]'],False)
                c.sendall(frame(0,0,sid,replies[sid][:16]))
            for sid in (3,1):
                c.sendall(frame(0,1,sid,replies[sid][16:]))
            while c.recv(4096):pass

        def no_h2(c,stop):
            self.assertEqual(c.selected_alpn_protocol(),'http/1.1')
            self.assertEqual(c.recv(1),b'')

        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            certificates(root)
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.minimum_version=ssl.TLSVersion.TLSv1_3
            # The refusal client closes immediately after ALPN. Avoid post-handshake ticket writes.
            ctx.num_tickets=0
            ctx.load_cert_chain(root/'leaf.pem',root/'leaf.key')
            for protocol,handler,want in [('h2',serve,b'first/second'),('http/1.1',no_h2,b'no h2')]:
                ctx.set_alpn_protocols([protocol])
                with peer(handler,ctx) as port:
                    self.assertEqual(run(binary,port,root/'ca.der').strip(),want)
