"""MPEG-1 Layer III mono profile. FFmpeg is an independent decoder only."""
from array import array
import math
import shutil
import subprocess
import unittest
from support import compile,run

class MP3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary=compile('tests/mp3.neo','mono-mp3')
        cls.samples=array('h',(round(11500*math.sin(2*math.pi*i*440/48000)+
                    5400*math.sin(2*math.pi*i*3600/48000)) for i in range(1152*8)))
        cls.wire=run(cls.binary,'encode',data=cls.samples.tobytes())
        cls.pcm=run(cls.binary,'decode',data=cls.wire)

    def test_roundtrip(self):
        self.assertEqual(len(self.wire),480*10)
        self.assertEqual(len(self.pcm),2304*10)
        actual=array('h',self.pcm)[1152:-1152]
        error=sum((x-y)**2 for x,y in zip(actual,self.samples))
        self.assertLess(error,0.06*sum(x*x for x in self.samples))

    def test_silence_and_invalid(self):
        silence=run(self.binary,'encode',data=bytes(2304))
        self.assertEqual(run(self.binary,'decode',data=silence),bytes(2304*3))
        self.assertEqual(run(self.binary,'encode',data=b'odd'),b'unsupported')
        for data in (self.wire[:-1],bytes(480),self.wire[:4]+b'\x80'+self.wire[5:],
                     self.wire[:6]+b'\xff\xff'+self.wire[8:]):
            self.assertEqual(run(self.binary,'decode',data=data),b'unsupported')

    @unittest.skipUnless(shutil.which('ffmpeg'),'requires FFmpeg as independent decoder')
    def test_ffmpeg(self):
        ref=subprocess.check_output(['ffmpeg','-loglevel','error','-f','mp3','-i','pipe:0',
            '-f','s16le','pipe:1'],input=self.wire,timeout=10)
        self.assertEqual(len(ref),len(self.pcm))
        self.assertLessEqual(max(abs(x-y) for x,y in zip(array('h',ref),array('h',self.pcm))),1)
