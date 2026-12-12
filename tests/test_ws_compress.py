import unittest,zlib
from support import compile,run

def compressed(data):
    c=zlib.compressobj(wbits=-15)
    return (c.compress(data)+c.flush(zlib.Z_SYNC_FLUSH))[:-4]

class Compression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary=compile('tests/ws_compress.neo','ws-compress')
    def test_fragmented_with_ping(self):
        text=('café'*800).encode()
        raw=compressed(text)
        wire=b'\x41\x02'+raw[:2]+b'\x89\x01z'+bytes([128,len(raw)-2])+raw[2:]
        self.assertEqual(run(self.binary,2,len(text),data=wire),text)
        self.assertEqual(run(self.binary,0,len(text),data=wire),b'invalid')
        self.assertEqual(run(self.binary,2,128,data=wire),b'invalid')
    def test_send(self):
        text=b'hello'*400
        raw=run(self.binary,1,4096,data=text)
        self.assertEqual(raw[:1],b'\xc1')
        self.assertEqual(raw[2:6],b'abcd')
        payload=bytes(c^raw[2+i%4] for i,c in enumerate(raw[6:]))
        self.assertEqual(zlib.decompress(payload+b'\0\0\xff\xff\x03\0',-15),text)
    def test_bad_rsv_and_data(self):
        for wire in (b'\xc9\0',b'\xc0\0',b'\xc1\1\xff',b'\x41\0\xc0\0'):
            self.assertEqual(run(self.binary,2,4096,data=wire),b'invalid')
