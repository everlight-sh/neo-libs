"""SIP messages, digest authentication, transactions and dialogs."""
import hashlib,os,re,socket,subprocess,time,unittest
from support import compile,run

INVITE=(b'INVITE sip:bob@biloxi.example.com;transport=tcp?subject=hi SIP/2.0\r\nVia: SIP/2.0/UDP pc33.atlanta.example.com:5070;branch=z9hG4bKnashds8;rport\r\n'
    b'Via: SIP/2.0/TLS [2001:db8::9:1]:5061;branch=z9hG4bK2\r\nMax-Forwards: 70\r\nTo: Bob <sip:bob@biloxi.example.com>\r\nFrom: "A. G. Bell, Esq." <sip:alice:pw@atlanta.example.com>;tag=1928301774\r\n'
    b'Call-ID: a84b4c76e66710\r\nCSeq: 314159 INVITE\r\nContact: <sip:alice@pc33.atlanta.example.com>;expires=60, "Mr. Watson, T" <sip:watson@worcester.example.com;lr>;q=0.7\r\n'
    b'Content-Type: application/sdp\r\nContent-Length: 4\r\n\r\nv=0\n')
# RFC 4475 3.1.1.1 in spirit: compact names, odd case, folded lines, spaces around colons, an unknown header.
TORTURE=(b'OPTIONS sip:user@example.com SIP/2.0\r\nv:  SIP / 2.0 / UDP\r\n    192.0.2.2;branch=z9hG4bK390skdjuw\r\nt : sip:user@example.com\r\nf: <sip:caller@example.net>;TAG=kdjuw\r\n'
    b'i: 123\r\ncseq:   8\r\n  OPTIONS\r\nl: 0\r\nNewFangledHeader:   newfangled value\r\n continued newfangled value\r\nm: sip:a@b\r\n\r\n')

class SipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.binary=compile('tests/sip_check.neo','sip-check')
    def sip(self,*args,data=b''):return run(self.binary,*args,data=data).decode()
    def scenario(self,name):return self.sip('scenario',name)
    def times(self,trace,what):return [int(t) for t in re.findall(r't=(\d+) state \d+ send '+what,trace)]
    def test_reads_a_request(self):
        shown=self.sip('show',data=INVITE)
        self.assertIn('request INVITE sip:bob@biloxi.example.com;transport=tcp?subject=hi\n',shown)
        self.assertIn('vias 2 top UDP pc33.atlanta.example.com 5070 branch [z9hG4bKnashds8] rport []\n',shown)
        self.assertIn('from display [A. G. Bell, Esq.] uri [sip:alice:pw@atlanta.example.com] tag [1928301774]\n',shown)
        self.assertIn('cseq 314159 INVITE\n',shown)
        self.assertIn('uri sip user [bob] host [biloxi.example.com] port 0 params [;transport=tcp] transport [tcp] headers [subject=hi] text sip:bob@biloxi.example.com;transport=tcp?subject=hi\n',shown)
        # A comma inside a quoted name does not split the Contact list.
        self.assertIn('contact [sip:alice@pc33.atlanta.example.com] params [;expires=60]\ncontact [sip:watson@worcester.example.com;lr] params [;q=0.7]\n',shown)
        self.assertIn('key z9hG4bKnashds8|pc33.atlanta.example.com:5070|INVITE\nbody 4\n',shown)
    def test_compact_names_folding_and_spacing(self):
        shown=self.sip('show',data=TORTURE)
        for line in ('header Via=SIP / 2.0 / UDP 192.0.2.2;branch=z9hG4bK390skdjuw','header To=sip:user@example.com','header Call-ID=123','header cseq=8 OPTIONS','vias 1 top UDP 192.0.2.2 0 branch [z9hG4bK390skdjuw] rport -',
            'header NewFangledHeader=newfangled value continued newfangled value','header Contact=sip:a@b','cseq 8 OPTIONS','from display [] uri [sip:caller@example.net] tag [kdjuw]'):self.assertIn(line+'\n',shown)
    def test_writes_back_with_its_own_content_length(self):
        text=self.sip('text',data=INVITE)
        self.assertTrue(text.endswith('Content-Length: 4\r\n\r\nv=0\nused %d\n'%len(INVITE)));self.assertEqual(text.count('Content-Length'),1)
        self.assertEqual(self.sip('text',data=text.rsplit('used',1)[0].encode()),text)
        # A datagram longer than its Content-Length: the rest is not part of the message.
        self.assertIn('used %d\n'%len(INVITE),self.sip('text',data=INVITE+b'junk'))
        # Line feeds alone, and no Content-Length in a datagram: the body is the rest.
        self.assertTrue(self.sip('text',data=b'SIP/2.0 200 OK\nVia: SIP/2.0/UDP h;branch=z9hG4bKx\nCSeq: 1 BYE\n\nbody').startswith('SIP/2.0 200 OK\r\nVia: SIP/2.0/UDP h;branch=z9hG4bKx\r\nCSeq: 1 BYE\r\nContent-Length: 4\r\n\r\nbody'))
    def test_refuses_what_is_not_sip(self):
        for bad,why in [(b'INVITE sip:a SIP/3.0\r\n\r\n','not SIP/2.0'),(b'INVITE sip:a\r\n\r\n','start line needs three parts'),(b'SIP/2.0 20 OK\r\n\r\n','status is not three digits'),
            (b'BYE sip:a SIP/2.0\r\nCSeq: 1 BYE','message has no end of headers'),(b'BYE sip:a SIP/2.0\r\nContent-Length: 9\r\n\r\nshort','body is shorter than Content-Length'),
            (b'BYE sip:a SIP/2.0\r\nContent-Length: -1\r\n\r\n','Content-Length is not a number'),(b'BYE sip:a SIP/2.0\r\nno colon here\r\n\r\n','header line has no name'),
            (b'BYE sip:a SIP/2.0\r\n'+b'X: 1\r\n'*300+b'\r\n','message has over 256 header lines'),(b'BYE sip:a SIP/2.0\r\nX: '+b'a'*70000+b'\r\n\r\n','message is over 64 KiB')]:
            self.assertEqual(self.sip('text',data=bad),'error: '+why+'\n',bad[:40])
    def test_stream_framing(self):
        self.assertEqual(self.sip('frame',data=INVITE+INVITE[:30]),'complete %d\n'%len(INVITE))
        self.assertEqual(self.sip('frame',data=INVITE[:-2]),'more 0\n');self.assertEqual(self.sip('frame',data=INVITE[:100]),'more 0\n')
        self.assertEqual(self.sip('frame',data=b'\r\n\r\n'+INVITE),'complete 4\n');self.assertEqual(self.sip('frame',data=b'GARBAGE\r\n\r\n'),'bad 0\n')
        self.assertEqual(self.sip('frame',data=b'BYE sip:a SIP/2.0\r\nl: 99999\r\n\r\n'),'bad 0\n')
    def test_lists_split_outside_quotes_and_brackets(self):
        self.assertEqual(self.sip('list',data=b'"a,b" <sip:x,y@h>;p="q,r" , <sip:z>,sip:w;v=1'),'["a,b" <sip:x,y@h>;p="q,r"]\n[<sip:z>]\n[sip:w;v=1]\n')
    def test_response_copies_what_it_must(self):
        text=self.sip('respond',data=INVITE.replace(b'Max-Forwards',b'Record-Route: <sip:p1;lr>\r\nMax-Forwards'))
        self.assertEqual(text,'SIP/2.0 180 Ringing\r\nVia: SIP/2.0/UDP pc33.atlanta.example.com:5070;branch=z9hG4bKnashds8;rport\r\nVia: SIP/2.0/TLS [2001:db8::9:1]:5061;branch=z9hG4bK2\r\nRecord-Route: <sip:p1;lr>\r\n'
            'To: "Bob" <sip:bob@biloxi.example.com>;tag=8321234356\r\nFrom: "A. G. Bell, Esq." <sip:alice:pw@atlanta.example.com>;tag=1928301774\r\nCall-ID: a84b4c76e66710\r\nCSeq: 314159 INVITE\r\nContent-Length: 0\r\n\r\n')
    def test_digest_vectors(self):
        # RFC 2617 3.5, and RFC 7616 3.9.1 for MD5 and SHA-256.
        self.assertEqual(self.sip('digest','MD5','Mufasa','testrealm@host.com','Circle Of Life','GET','/dir/index.html','dcd98b7102dd2f0e8b11d0f600bfb0c093','00000001','0a4f113b','auth'),'6629fae49393a05397450978507c4ef1\n')
        args=('Mufasa','http-auth@example.org','Circle of Life','GET','/dir/index.html','7ypf/xlj9XXwfDPEoM4URrv/xwf94BcCAzFZH4GiTo0v','00000001','f2/wE4q74E6zIJEtWaHKaf5wv/H5QzzpXusqGemxURZJ','auth')
        self.assertEqual(self.sip('digest','MD5',*args),'8ca523f5e9506fed4657c9700eebdbec\n')
        self.assertEqual(self.sip('digest','SHA-256',*args),'753927fa0e85d155564e2e272a28d1802ca10daf4496794697cf8db5856cb6c1\n')
        # Without qop (RFC 2069 form) and the -sess variant, against the definitions.
        h=lambda t:hashlib.md5(t.encode()).hexdigest()
        self.assertEqual(self.sip('digest','MD5','u','r','p','REGISTER','sip:r','n','','',''),h(h('u:r:p')+':n:'+h('REGISTER:sip:r'))+'\n')
        self.assertEqual(self.sip('digest','MD5-sess','u','r','p','REGISTER','sip:r','n','00000002','c','auth'),h(h(h('u:r:p')+':n:c')+':n:00000002:c:auth:'+h('REGISTER:sip:r'))+'\n')
    def test_answers_a_challenge_and_checks_the_answer(self):
        out=self.sip('answer',data=b'Digest realm="atlanta.example.com", qop="auth-int, auth", nonce="84a4cc6f3082121f32b42a2187831a9e", opaque="a \\"quoted\\" word", algorithm=SHA-256, stale=FALSE')
        value,verdict=out.strip().split('\n')
        h=lambda t:hashlib.sha256(t.encode()).hexdigest()
        expected=h(h('alice:atlanta.example.com:secret')+':84a4cc6f3082121f32b42a2187831a9e:00000001:0a4f113b:auth:'+h('INVITE:sip:bob@example.com'))
        self.assertEqual(value,'Digest username="alice", realm="atlanta.example.com", nonce="84a4cc6f3082121f32b42a2187831a9e", uri="sip:bob@example.com", response="'+expected+'", algorithm=SHA-256, qop=auth, nc=00000001, cnonce="0a4f113b", opaque="a "quoted" word"')
        # Right password and method only.
        self.assertEqual(verdict,'valid invalid invalid')
        self.assertIn('algorithm=MD5\n',self.sip('answer',data=b'Digest realm="r", nonce="n"'))
        for bad in (b'Basic realm="r"',b'Digest realm="r"',b'Digest realm="r", nonce="n", algorithm=SHA-512-256',b'Digest realm="r", nonce="n", qop="auth-int"'):self.assertEqual(self.sip('answer',data=bad),'bad challenge\n')
    def test_client_invite_repeats_then_gives_up(self):
        trace=self.scenario('client-invite-lost')
        self.assertEqual(self.times(trace,'INVITE'),[0,500,1500,3500,7500,15500,31500]);self.assertIn('t=32000 state 4 timeout\n',trace)
        # Over TCP or TLS nothing is repeated.
        self.assertEqual(self.scenario('client-invite-reliable-lost'),'t=0 state 0 send INVITE sip:bob@biloxi.example.com SIP/2.0\nt=32000 state 4 timeout\nend state 4 wake -1\n')
    def test_client_invite_acknowledges_a_refusal_itself(self):
        trace=self.scenario('client-invite-refused')
        self.assertEqual(self.times(trace,'INVITE'),[0,500]);self.assertIn('t=700 state 1 deliver\n',trace);self.assertEqual(self.times(trace,'ACK'),[900,1400])
        self.assertIn('t=900 state 2 send ACK sip:bob@biloxi.example.com SIP/2.0 deliver\n',trace);self.assertNotIn('t=1400 state 2 send ACK sip:bob@biloxi.example.com SIP/2.0 deliver',trace)
        self.assertIn('ACK sip:bob@biloxi.example.com SIP/2.0\r\nVia: SIP/2.0/UDP client.atlanta.example.com:5060;branch=z9hG4bK74bf9\r\nMax-Forwards: 70\r\nFrom: "Alice" <sip:alice@atlanta.example.com>;tag=9fxced76sl\r\n'
            'To: <sip:bob@biloxi.example.com>;tag=a6c85cf\r\nCall-ID: 3848276298220188511@atlanta.example.com\r\nCSeq: 1 ACK\r\nContent-Length: 0\r\n\r\n',trace)
        self.assertIn('t=32900 state 4\n',trace)
        self.assertEqual(self.scenario('client-invite-answered'),'t=0 state 0 send INVITE sip:bob@biloxi.example.com SIP/2.0\nt=300 state 4 deliver\nt=800 state 4\nend state 4 wake -1\n')
    def test_client_request_repeats_up_to_four_seconds_apart(self):
        trace=self.scenario('client-other-lost')
        self.assertEqual(self.times(trace,'OPTIONS'),[0,500,1500,3500,7500,11500,15500,19500,23500,27500,31500]);self.assertIn('t=32000 state 4 timeout\n',trace)
        slow=self.scenario('client-other-slow')
        self.assertEqual(self.times(slow,'OPTIONS'),[0,500,4600,8600]);self.assertIn('t=9000 state 2 deliver\nt=9100 state 2\nt=14000 state 4\n',slow)
    def test_server_invite(self):
        trace=self.scenario('server-invite-refused')
        self.assertEqual(self.times(trace,'SIP/2.0 180 Ringing'),[50,500]);self.assertEqual(self.times(trace,'SIP/2.0 486 Busy Here'),[800,1300,2300])
        self.assertIn('t=2400 state 3\nt=7400 state 4\n',trace)
        lost=self.scenario('server-invite-unacknowledged')
        self.assertEqual(self.times(lost,'SIP/2.0 486 Busy Here'),[0,500,1500,3500,7500,11500,15500,19500,23500,27500,31500]);self.assertIn('t=32000 state 4 timeout\n',lost)
        # After a 2xx the transaction absorbs repeated INVITEs and hands the ACK to the application.
        self.assertEqual(self.scenario('server-invite-answered'),'t=100 state 5 send SIP/2.0 200 OK\nt=600 state 5\nt=700 state 5 deliver\nt=32100 state 4\nend state 4 wake -1\n')
    def test_server_request(self):
        self.assertEqual(self.scenario('server-other'),'t=0 state 0 deliver\nt=500 state 0\nt=600 state 2 send SIP/2.0 200 OK\nt=1500 state 2 send SIP/2.0 200 OK\nt=1600 state 2\nt=32600 state 4\nend state 4 wake -1\n')
    def test_cancel(self):
        self.assertEqual(self.scenario('cancel'),'CANCEL sip:bob@biloxi.example.com SIP/2.0\r\nVia: SIP/2.0/UDP client.atlanta.example.com:5060;branch=z9hG4bK74bf9\r\nMax-Forwards: 70\r\n'
            'From: "Alice" <sip:alice@atlanta.example.com>;tag=9fxced76sl\r\nTo: <sip:bob@biloxi.example.com>\r\nCall-ID: 3848276298220188511@atlanta.example.com\r\nCSeq: 1 CANCEL\r\nRoute: <sip:proxy.example.com;lr>\r\nContent-Length: 0\r\n\r\n')
    def test_dialog(self):
        out=self.scenario('dialog');common='From: "Alice" <sip:alice@atlanta.example.com>;tag=9fxced76sl\r\nTo: <sip:bob@biloxi.example.com>;tag=314159\r\nCall-ID: 3848276298220188511@atlanta.example.com\r\n'
        self.assertIn('caller ok state 1 key 3848276298220188511@atlanta.example.com|9fxced76sl|314159 same yes\n',out)
        # Loose routing: the target is the Request-URI; the route set is the response's Record-Route bottom to top.
        routes='Route: <sip:p2.example.com;lr>\r\nRoute: <sip:p1.example.com;lr>\r\n'
        self.assertIn('ACK sip:bob@192.0.2.4:5070;transport=udp SIP/2.0\r\nVia: SIP/2.0/UDP client.atlanta.example.com:5060;branch=z9hG4bKack\r\nMax-Forwards: 70\r\n'+common+'CSeq: 1 ACK\r\n'+routes,out)
        self.assertIn(common+'CSeq: 2 INFO\r\n'+routes,out);self.assertIn(common+'CSeq: 3 BYE\r\n'+routes,out)
        # The called side with a strict first hop: that hop is the Request-URI and the target goes last.
        self.assertIn('-- callee ok key 3848276298220188511@atlanta.example.com|314159|9fxced76sl same yes\nBYE sip:strict.example.com SIP/2.0\r\nVia: SIP/2.0/UDP 192.0.2.4:5070;branch=z9hG4bKb2\r\nMax-Forwards: 70\r\n'
            'From: <sip:bob@biloxi.example.com>;tag=314159\r\nTo: "Alice" <sip:alice@atlanta.example.com>;tag=9fxced76sl\r\nCall-ID: 3848276298220188511@atlanta.example.com\r\nCSeq: 1 BYE\r\n'
            'Route: <sip:p1.example.com;lr>\r\nRoute: <sip:alice@client.atlanta.example.com>\r\n',out)
        # In order, a repeated number, BYE ends it, then nothing more; a 180 without a tag makes no dialog.
        self.assertTrue(out.endswith('-- receive 0 500 0 state 2 481 early none dtmf [#]\n'))

# A peer built from tests/peers/sip (github.com/emiago/sipgo); set SIP_PEER to its binary.
PEER=os.environ.get('SIP_PEER','/root/neo/oracle/sip/sippeer')
def free_port(even):
    while True:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        if (port%2==0)==even:return port
@unittest.skipUnless(os.path.exists(PEER),'no SIP peer binary')
class SipLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.binary=compile('tests/sip_live.neo','sip-live')
    def lines(self,text):return [l for l in text.decode().splitlines() if 'level=' not in l]
    def test_calls_another_implementation(self):
        port=free_port(True);peer=subprocess.Popen([PEER,'server',str(port)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        try:
            time.sleep(.5);mine=run(self.binary,'call',str(port)).decode();theirs=self.lines(peer.communicate(timeout=20)[0])
        finally:peer.kill()
        self.assertEqual(mine,'INVITE 407\nINVITE 180 200 dialog confirmed codec PCMA\nINFO 200\nBYE 200\n')
        self.assertEqual(sorted(theirs),sorted(['listening','challenged','authorized neo offer 3','answered','ack','info Signal=5 Duration=160','bye']))
    def answered(self,even):
        port=free_port(even);mine=subprocess.Popen([self.binary,'answer',str(port)],stdout=subprocess.PIPE)
        try:
            time.sleep(.5);theirs=self.lines(subprocess.run([PEER,'client',str(port)],capture_output=True,timeout=25).stdout);ours=mine.communicate(timeout=20)[0].decode()
        finally:mine.kill()
        self.assertEqual([l for l in theirs if l!='response 180'],['response 407','response 200','m=audio 42000 RTP/AVP 0 8 101','info 200','bye done'])
        self.assertEqual(ours,'listening\nchallenged\nack\nauthorized peer answered PCMU\nack\ninfo 200 signal 7\nbye 200\ndone\n')
    def test_is_called_with_an_md5_challenge(self):self.answered(True)
    def test_is_called_with_a_sha256_challenge(self):self.answered(False)

if __name__=='__main__':unittest.main()
