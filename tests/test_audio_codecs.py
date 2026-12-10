"""G.722, sample-rate conversion and voice detection in the audio package."""
import math,random,struct,unittest
from support import ROOT,compile,run

def tone(rate,hz,seconds,level=8000.0):
    return struct.pack('<%dh'%int(rate*seconds),*[int(round(level*math.sin(2*math.pi*hz*i/rate))) for i in range(int(rate*seconds))])
def samples(pcm):return list(struct.unpack('<%dh'%(len(pcm)//2),pcm))
def fit(values,rate,hz):
    """Least-squares fit of one sinusoid: (power of the fitted tone, power of what is left)."""
    n=len(values);s=[math.sin(2*math.pi*hz*i/rate) for i in range(n)];c=[math.cos(2*math.pi*hz*i/rate) for i in range(n)]
    ss=sum(x*x for x in s);cc=sum(x*x for x in c);sc=sum(x*y for x,y in zip(s,c));vs=sum(v*x for v,x in zip(values,s));vc=sum(v*x for v,x in zip(values,c))
    det=ss*cc-sc*sc;a=(vs*cc-vc*sc)/det;b=(vc*ss-vs*sc)/det
    rest=sum((v-a*x-b*y)**2 for v,x,y in zip(values,s,c))/n
    return (a*a+b*b)/2,rest
def db(ratio):return 10*math.log10(max(ratio,1e-30))

class AudioCodecs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary=compile('tests/audio_codec.neo','audio-codec');cls.fixtures=ROOT/'tests/fixtures'
    def codec(self,*args,data):return run(self.binary,*args,data=data,timeout=60)
    def test_g722_encoder_matches_reference(self):
        # Expected bytes recorded from a Go reference implementation that is not part of this repository.
        pcm=(self.fixtures/'g722-input.pcm').read_bytes()
        self.assertEqual(self.codec('g722-encode',data=pcm),(self.fixtures/'g722-encoded.bin').read_bytes())
    def test_g722_decoder_matches_reference_except_where_it_saturates(self):
        got=samples(self.codec('g722-decode',data=(self.fixtures/'g722-encoded.bin').read_bytes()))
        want=samples((self.fixtures/'g722-decoded.pcm').read_bytes())
        self.assertEqual(len(got),len(want))
        different=[(g,w) for g,w in zip(got,want) if g!=w]
        # The reference wraps a sample beyond 16 bits; this decoder clips it.
        self.assertLess(len(different),8)
        for g,w in different:self.assertIn(g,(32767,-32768))
    def test_g722_round_trip_keeps_a_tone(self):
        pcm=tone(16000,1000,0.5)
        back=samples(self.codec('g722-decode',data=self.codec('g722-encode',data=pcm)))
        power,rest=fit(back[2000:7000],16000,1000)
        self.assertGreater(db(power/rest),25);self.assertAlmostEqual(math.sqrt(2*power),8000,delta=400)
    def test_g722_rejects_an_odd_sample_count(self):
        with self.assertRaises(AssertionError):self.codec('g722-encode',data=b'\0'*6)
    def test_resampler_keeps_tones_and_levels(self):
        for source,target,hz in [(8000,16000,1000),(16000,8000,1000),(8000,48000,1000),(48000,8000,1000),(24000,16000,3000),(44100,48000,1000),(48000,44100,5000),(16000,24000,440)]:
            with self.subTest(source=source,target=target):
                out=samples(self.codec('resample',source,target,0,data=tone(source,hz,0.5)))
                self.assertAlmostEqual(len(out),int(0.5*target),delta=target//100+2)
                middle=out[len(out)//4:len(out)*3//4];power,rest=fit(middle,target,hz)
                self.assertGreater(db(power/rest),60,(source,target));self.assertAlmostEqual(math.sqrt(2*power),8000,delta=40)
    def test_resampler_removes_what_the_new_rate_cannot_hold(self):
        for source,target,hz in [(16000,8000,6000),(48000,8000,5000),(48000,16000,11000),(24000,8000,7000)]:
            out=samples(self.codec('resample',source,target,0,data=tone(source,hz,0.5)))
            middle=out[len(out)//4:len(out)*3//4];power=sum(v*v for v in middle)/len(middle)
            self.assertLess(db(power/(8000*8000/2)),-55,(source,target,hz))
    def test_resampler_in_pieces_equals_one_call(self):
        random.seed(9);pcm=struct.pack('<4000h',*[random.randint(-20000,20000) for _ in range(4000)])
        for source,target in [(8000,16000),(48000,8000),(44100,48000)]:
            whole=self.codec('resample',source,target,0,data=pcm)
            for piece in (2,14,320,1922):self.assertEqual(self.codec('resample',source,target,piece,data=pcm),whole,(source,target,piece))
    def test_resampler_refuses_rates_out_of_range(self):
        with self.assertRaises(AssertionError):self.codec('resample',1000,8000,0,data=b'')
    def test_voice_detection(self):
        random.seed(4);rate=8000;frame=160
        noise=lambda n,level:[random.randint(-level,level) for _ in range(n)]
        voice=lambda n:[int(6000*math.sin(2*math.pi*180*i/rate)+2500*math.sin(2*math.pi*700*i/rate))+random.randint(-60,60) for i in range(n)]
        parts=noise(rate,60)+voice(rate//2)+noise(rate,60)+noise(rate//2,5000)+noise(rate//2,60)
        marks=self.codec('vad',2,frame*2,data=struct.pack('<%dh'%len(parts),*parts)).decode()
        self.assertEqual(len(marks),len(parts)//frame)
        self.assertNotIn('1',marks[:50]);self.assertEqual(marks[51:74],'1'*23)
        # Held for seven frames after the voice stops, then quiet again.
        self.assertEqual(marks[75:82],'1'*7);self.assertNotIn('1',marks[82:125])
        # Loud hiss is not voice.
        self.assertNotIn('1',marks[125:])

if __name__=='__main__':unittest.main()
