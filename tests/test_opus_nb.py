"""Decode the actual Neo output with an independent libopus decoder."""
from array import array
import ctypes as c
import ctypes.util
import math
import os
import random
import unittest
from support import compile,run

def packets(wire):
    while wire:
        size=wire[0]
        assert 0<size<len(wire)
        yield wire[1:1+size]
        wire=wire[1+size:]

class OpusSpeech(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary=compile('tests/opus_nb.neo','opus-nb')
        cls.samples=array('h',(round(12500*math.sin(2*math.pi*i*440/8000)) for i in range(1600)))
        cls.wire=run(cls.binary,'encode',data=cls.samples.tobytes())
        cls.result=run(cls.binary,'decode',data=cls.wire)

    def test_speech_with_history(self):
        self.assertEqual(len(list(packets(self.wire))),20)
        self.assertEqual(len(self.result),3200)
        actual=array('h',self.result)
        self.assertLess(sum((x-y)**2 for x,y in zip(actual[5:],self.samples))/1595,300**2)

    def test_refusals(self):
        for wire in [self.wire[:-1],bytes([0]),self.wire[:1]+b'\x08'+self.wire[2:],
                     self.wire[:10]+b'\0'+self.wire[11:],b'\xa0'+bytes(160)]:
            self.assertEqual(run(self.binary,'decode',data=wire),b'unsupported')
        self.assertEqual(run(self.binary,'encode',data=bytes(159)),b'unsupported')

    def test_libopus_samples(self):
        name=os.environ.get('NEO_OPUS_ORACLE_LIBRARY') or ctypes.util.find_library('opus')
        if not name:self.skipTest('libopus decoder unavailable')
        lib=c.CDLL(name)
        lib.opus_decoder_create.restype=c.c_void_p
        lib.opus_decode.argtypes=[c.c_void_p,c.c_char_p,c.c_int,c.c_void_p,c.c_int,c.c_int]
        decoder=c.c_void_p(lib.opus_decoder_create(8000,1,None))
        self.assertTrue(decoder)
        try:
            rng=random.Random(78)
            samples=self.samples+array('h',[0]*240+[-32768]*240+[32767]*240+
                                        [rng.randrange(-32768,32768) for _ in range(1600)])
            wire=run(self.binary,'encode',data=samples.tobytes())
            actual=array('h',run(self.binary,'decode',data=wire))
            expected=array('h')
            for packet in packets(wire):
                frame=(c.c_int16*80)()
                self.assertEqual(lib.opus_decode(decoder,packet,len(packet),frame,80,0),80)
                expected.extend(frame)
            self.assertEqual(len(expected),len(samples))
            self.assertEqual(actual,expected)
        finally:
            lib.opus_decoder_destroy(decoder)
