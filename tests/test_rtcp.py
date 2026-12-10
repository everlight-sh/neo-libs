"""RTCP packets against github.com/pion/rtcp (recorded with tests/peers/rtcp), receiver statistics against RFC 3550 appendix A, and DTMF events."""
import random,unittest
from support import compile,run

REFERENCE={
 'sr':'82c80012902f9e2eda8bd1fcdddda05aaaf4edd5000000010000000211223344250004d200021a2b0000004da1b2c3d400010000fedcba980000000000000007000000000000000000000000',
 'rr':'81c900070102030411223344250004d200021a2b0000004da1b2c3d400010000',
 'sdes':'81ca0005902f9e2e010b6e656f406578616d706c65000000',
 'bye':'81cb0003902f9e2e04646f6e65000000',
 'nack':'81cd000601020304902f9e2e0064801100750000012c0000ffff0009',
 'pli':'81ce000201020304902f9e2e',
 'fir':'84ce00040102030400000000902f9e2e09000000',
 'remb':'8fce0006010203040000000052454d42021a20df902f9e2e11223344'}
REFERENCE['compound']=''.join(REFERENCE[k] for k in ('sr','sdes','nack','remb','bye'))
A=' [11223344 fraction 37 lost 1234 highest 137771 jitter 77 last a1b2c3d4 delay 65536]'
SHOWN={
 'sr':'sender 902f9e2e ntp da8bd1fc.dddda05a rtp aaf4edd5 packets 1 octets 2'+A+' [fedcba98 fraction 0 lost 0 highest 7 jitter 0 last 00000000 delay 0]\n',
 'rr':'receiver 01020304'+A+'\n','sdes':'description 902f9e2e cname neo@example\n','bye':'goodbye 902f9e2e reason [done]\n',
 'nack':'nack 01020304 media 902f9e2e 100 101 105 116 117 300 65535 0 3\n','pli':'picture loss 01020304 media 902f9e2e\n',
 'fir':'full intra 01020304 media 902f9e2e sequence 9\n','remb':'remb 01020304 bitrate 8927168 902f9e2e 11223344\n'}
SHOWN['compound']=''.join(SHOWN[k] for k in ('sr','sdes','nack','remb','bye'))

class Receiver:
    """RFC 3550 appendix A.1, A.3 and A.8, written out directly."""
    def __init__(self):self.started=False;self.jitter=0;self.expected_prior=self.received_prior=0
    def packet(self,seq,ts,arrival):
        transit=arrival-ts
        if not self.started:self.started=True;self.base=self.max=seq;self.cycles=0;self.received=1;self.transit=transit;return
        d=(transit-self.transit)&0xffffffff
        if d>=1<<31:d-=1<<32
        self.transit=transit;self.jitter+=abs(d)-((self.jitter+8)>>4);self.received+=1
        delta=(seq-self.max)&0xffff
        if 0<delta<0x8000:
            if seq<self.max:self.cycles+=1<<16
            self.max=seq
    def report(self):
        extended=self.cycles+self.max;expected=extended-self.base+1;lost=expected-self.received
        interval=expected-self.expected_prior;got=self.received-self.received_prior;self.expected_prior=expected;self.received_prior=self.received
        gone=interval-got;fraction=0 if interval==0 or gone<=0 else min(255,(gone<<8)//interval)
        return fraction,lost,extended,self.jitter>>4

class RtcpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.binary=compile('tests/rtcp_check.neo','rtcp-check')
    def test_writes_the_same_bytes_as_the_reference(self):
        for name,expected in REFERENCE.items():
            with self.subTest(name):self.assertEqual(run(self.binary,'build',name).hex(),expected)
    def test_reads_the_reference_packets(self):
        for name,expected in SHOWN.items():
            with self.subTest(name):self.assertEqual(run(self.binary,'show',data=bytes.fromhex(REFERENCE[name])).decode(),expected)
    def test_negative_loss_padding_and_unknown_packets(self):
        self.assertIn('lost -5 ',run(self.binary,'show',data=run(self.binary,'build','negative')).decode())
        # A padded goodbye, then an application packet the package does not interpret.
        padded=bytes.fromhex('a1cb0003902f9e2e0000000000000008')+bytes.fromhex('80cc0002000000016e656f21')
        self.assertEqual(run(self.binary,'show',data=padded).decode(),'goodbye 902f9e2e reason []\nother 204 format 0 body 8\n')
    def test_refuses_damaged_datagrams(self):
        raw=bytes.fromhex(REFERENCE['compound'])
        for bad,why in [(b'','empty datagram'),(raw[:-1],'packet is longer than the datagram'),(raw[:len(raw)-14]+b'\x81','packet is cut short'),(b'\x41'+raw[1:],'not RTCP version 2'),
            (bytes.fromhex('a1cb0001902f9e09'),'padding is longer than the packet')]:
            self.assertEqual(run(self.binary,'show',data=bad).decode(),'error: '+why+'\n')
        for i in range(0,len(raw)):
            cut=run(self.binary,'show',data=raw[:i]).decode()
            self.assertTrue(cut.startswith('error: ') or i in (76,100,128,156),(i,cut))
    def test_receiver_statistics_follow_rfc3550(self):
        rng=random.Random(5);lines=[];ours=Receiver();expected=[];seq=65500;ts=4000000000;now=0
        for i in range(900):
            seq=(seq+1)&0xffff;ts=(ts+160)&0xffffffff;now+=160+rng.randint(-40,40)
            if rng.random()<.07:continue
            hold=[(seq,ts,now)]
            if rng.random()<.05:hold.append(hold[0])
            for s,t,a in hold:lines.append('%d %d %d'%(s,t,a));ours.packet(s,t,a)
            if i%150==149:
                lines.append('report 0');f,l,e,j=ours.report();expected.append(' [0000004d fraction %d lost %d highest %d jitter %d last 00000000 delay 0]'%(f,l,e,j))
        out=run(self.binary,'stats',data='\n'.join(lines).encode()).decode()
        self.assertEqual(out,'\n'.join(expected)+'\n');self.assertIn('highest 66',expected[-1][:60]+expected[-1])
    def test_sender_report_timing(self):
        # A sender report heard at 1,000 ms, a block sent at 1,250 ms: last is the middle of its NTP time and the delay is a quarter second.
        out=run(self.binary,'stats',data=b'10 0 0\nheard 3666596348 3722289242 1000\nreport 1250\n').decode()
        self.assertEqual(out,' [0000004d fraction 0 lost 0 highest 10 jitter 0 last d1fcdddd delay 16384]\n')
        # Round trip: now - last - delay, in 1/65536 s: 2.5 s later, 1 s of that held by the receiver.
        self.assertEqual(run(self.binary,'trip',str(0xd1fcdddd),str(65536),str(3666596350),str(3722289242+(1<<31))).decode(),'1500\n')
        self.assertEqual(run(self.binary,'trip','0','0','5','5').decode(),'-1\n')
    def test_dtmf_events(self):
        self.assertEqual(run(self.binary,'dtmf','5','going','800').decode(),'050a0320 5 going 10 800\n')
        self.assertEqual(run(self.binary,'dtmf','#','end','1600').decode(),'0b8a0640 # end 10 1600\n')
        self.assertEqual(run(self.binary,'dtmf','d','end','160').decode(),'0f8a00a0 D end 10 160\n')

if __name__=='__main__':unittest.main()
