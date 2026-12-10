"""Session descriptions: reading, writing, and the audio offer/answer."""
import unittest
from support import compile,run

CARRIER=(b'v=0\r\no=- 3906111 3906112 IN IP4 203.0.113.5\r\ns=SIP Call\r\nc=IN IP4 203.0.113.9\r\nt=0 0\r\n'
    b'm=audio 16390 RTP/AVP 9 8 0 18 101\r\na=rtpmap:9 G722/8000\r\na=rtpmap:8 PCMA/8000\r\na=rtpmap:0 PCMU/8000\r\na=rtpmap:18 G729/8000\r\n'
    b'a=fmtp:18 annexb=no\r\na=rtpmap:101 telephone-event/8000\r\na=fmtp:101 0-16\r\na=ptime:20\r\na=sendrecv\r\n')
STATIC=b'v=0\no=alice 1 1 IN IP4 a.example\ns=-\nc=IN IP4 192.0.2.1\nt=0 0\nm=audio 5004 RTP/AVP 0 8\na=sendonly\n'
SECURE=(b'v=0\r\no=- 1 1 IN IP6 2001:db8::1\r\ns=-\r\nt=0 0\r\na=recvonly\r\nm=audio 30000 RTP/SAVP 0\r\nc=IN IP6 2001:db8::2\r\n'
    b'a=crypto:1 AES_CM_128_HMAC_SHA1_80 inline:WVNfX19zZW1jdGwgKCkgewkyMjA7fQp9CnVubGVz|2^20|1:4\r\na=crypto:2 AES_CM_128_HMAC_SHA1_32 inline:AAAA\r\n')
BROWSER=(b'v=0\r\no=- 4611731400430051336 2 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\na=group:BUNDLE 0\r\na=msid-semantic: WMS\r\n'
    b'm=audio 9 UDP/TLS/RTP/SAVPF 111 63 9 0 8 13 110 126\r\nc=IN IP4 0.0.0.0\r\na=rtcp:9 IN IP4 0.0.0.0\r\na=ice-ufrag:4ZcD\r\na=ice-pwd:2/1muCWoOi3uLifh0NuRHlXW\r\n'
    b'a=ice-options:trickle\r\na=fingerprint:sha-256 75:74:5A:A6:A4:E5:52:F4:A7:67:4C:01:C7:EE:91:3F:21:3D:A2:E3:53:7B:6F:30:86:F2:30:AA:65:FB:04:24\r\n'
    b'a=setup:actpass\r\na=mid:0\r\na=sendrecv\r\na=rtcp-mux\r\na=rtpmap:111 opus/48000/2\r\na=fmtp:111 minptime=10;useinbandfec=1\r\na=rtpmap:63 red/48000/2\r\n'
    b'a=rtpmap:9 G722/8000\r\na=rtpmap:0 PCMU/8000\r\na=rtpmap:8 PCMA/8000\r\na=rtpmap:13 CN/8000\r\na=rtpmap:110 telephone-event/48000\r\na=rtpmap:126 telephone-event/8000\r\n'
    b'a=candidate:1 1 udp 2122260223 192.0.2.4 54321 typ host\r\na=candidate:2 1 udp 1686052607 198.51.100.4 54321 typ srflx raddr 192.0.2.4 rport 54321\r\n'
    b'm=video 9 UDP/TLS/RTP/SAVPF 96\r\na=rtpmap:96 VP8/90000\r\na=inactive\r\n')

class SdpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.binary=compile('tests/sdp_check.neo','sdp-check')
    def sdp(self,mode,data=b''):return run(self.binary,mode,data=data).decode()
    def test_reads_and_writes_back(self):
        for text in (CARRIER,BROWSER):self.assertEqual(self.sdp('text',text),text.decode())
        # Line feeds alone are read; the address family follows the address.
        self.assertEqual(self.sdp('text',STATIC),STATIC.decode().replace('\n','\r\n'))
        self.assertEqual(self.sdp('text',self.sdp('text',SECURE).encode()),self.sdp('text',SECURE))
        self.assertIn('o=- 1 1 IN IP6 2001:db8::1\r\n',self.sdp('text',SECURE))
    def test_codecs_direction_and_address(self):
        self.assertEqual(self.sdp('info',CARRIER),'media audio 16390 RTP/AVP at 203.0.113.9 sendrecv\ncodec 9 G722 8000 1 []\ncodec 8 PCMA 8000 1 []\ncodec 0 PCMU 8000 1 []\n'
            'codec 18 G729 8000 1 [annexb=no]\ncodec 101 telephone-event 8000 1 [0-16]\nptime [20] ufrag [] candidates 0\n')
        # No rtpmap: the static payload table. The media's direction wins over none at the session.
        self.assertEqual(self.sdp('info',STATIC),'media audio 5004 RTP/AVP at 192.0.2.1 sendonly\ncodec 0 PCMU 8000 1 []\ncodec 8 PCMA 8000 1 []\nptime [] ufrag [] candidates 0\n')
        # The session's direction and the media's own address apply.
        self.assertEqual(self.sdp('info',SECURE),'media audio 30000 RTP/SAVP at 2001:db8::2 recvonly\ncodec 0 PCMU 8000 1 []\n'
            'crypto 1 AES_CM_128_HMAC_SHA1_80 WVNfX19zZW1jdGwgKCkgewkyMjA7fQp9CnVubGVz\ncrypto 2 AES_CM_128_HMAC_SHA1_32 AAAA\nptime [] ufrag [] candidates 0\n')
        info=self.sdp('info',BROWSER)
        self.assertIn('codec 111 opus 48000 2 [minptime=10;useinbandfec=1]\n',info);self.assertTrue(info.endswith('ptime [] ufrag [4ZcD] candidates 2\n'))
    def test_offer(self):
        self.assertEqual(self.sdp('offer'),'v=0\r\no=- 1234 1 IN IP4 192.0.2.10\r\ns=-\r\nc=IN IP4 192.0.2.10\r\nt=0 0\r\nm=audio 40000 RTP/AVP 8 0 9 101\r\n'
            'a=rtpmap:8 PCMA/8000\r\na=rtpmap:0 PCMU/8000\r\na=rtpmap:9 G722/8000\r\na=rtpmap:101 telephone-event/8000\r\na=fmtp:101 0-16\r\na=ptime:20\r\na=sendrecv\r\n')
        self.assertEqual(self.sdp('text',self.sdp('offer').encode()),self.sdp('offer'))
    def test_answer_keeps_the_offerers_order_and_numbers(self):
        self.assertEqual(self.sdp('answer',CARRIER),'v=0\r\no=- 99 1 IN IP4 198.51.100.7\r\ns=-\r\nc=IN IP4 198.51.100.7\r\nt=0 0\r\nm=audio 50000 RTP/AVP 9 8 0 101\r\n'
            'a=rtpmap:9 G722/8000\r\na=rtpmap:8 PCMA/8000\r\na=rtpmap:0 PCMU/8000\r\na=rtpmap:101 telephone-event/8000\r\na=fmtp:101 0-16\r\na=ptime:20\r\na=sendrecv\r\n')
        self.assertIn('m=audio 50000 RTP/AVP 0 8\r\n',self.sdp('answer',STATIC));self.assertIn('a=recvonly\r\n',self.sdp('answer',STATIC))
        # The browser's 8 kHz telephone events (126) are taken, its 48 kHz ones are not; video is refused with port 0.
        answer=self.sdp('answer',BROWSER)
        self.assertIn('m=audio 50000 UDP/TLS/RTP/SAVPF 9 0 8 126\r\n',answer);self.assertIn('m=video 0 UDP/TLS/RTP/SAVPF 96\r\n',answer);self.assertNotIn('opus',answer)
    def test_refusals(self):
        self.assertEqual(self.sdp('answer',CARRIER.replace(b'9 8 0 18 101',b'18').replace(b'a=rtpmap:9 G722/8000\r\na=rtpmap:8 PCMA/8000\r\na=rtpmap:0 PCMU/8000\r\n',b'')),'error: no common audio codec\n')
        self.assertEqual(self.sdp('answer',b'v=0\r\no=- 1 1 IN IP4 h\r\ns=-\r\nt=0 0\r\nm=video 9 RTP/AVP 96\r\n'),'error: offer has no audio\n')
        self.assertEqual(self.sdp('text',b'o=- 1 1 IN IP4 h\r\n'),'error: session description must start with v=0\n')
        self.assertEqual(self.sdp('text',b'v=0\r\ns=-\r\n'),'error: session description has no o= line\n')
        self.assertEqual(self.sdp('text',b'v=0\r\no=- 1 1 IN IP4\r\n'),'error: o= line needs six fields\n')
        self.assertEqual(self.sdp('text',b'v=0\r\no=- 1 1 IN IP4 h\r\ngarbage\r\n'),'error: line is not type=value\n')
        self.assertEqual(self.sdp('text',b'v=0\r\no=- 1 1 IN IP4 h\r\nm=audio 70000 RTP/AVP 0\r\n'),'error: m= line needs a kind, a port and a protocol\n')
        self.assertEqual(self.sdp('text',b'v=0\r\n'+b'a=x\r\n'*14000),'error: session description is over 64 KiB\n')

if __name__=='__main__':unittest.main()
