"""The adaptive jitter buffer of the rtp package, driven by simulated networks.

A sender emits one frame every frame interval; a network model gives each packet a
delay or drops it; the receiver pops one frame every interval. The checks are about
what a listener gets: the order of frames, how many are concealed, and how long audio
waits in the buffer when the network is calm, bursty, lossy or drifting."""
import random,unittest
from support import compile,run

class Sim:
    def __init__(self,clock=8000,frame=160,floor=20,ceiling=400,base=1000,ssrc=7):
        self.clock,self.frame,self.base,self.ssrc=clock,frame,base,ssrc
        self.ms=frame*1000/clock
        self.events=[];self.sent={};self.lines=['new %d %d %d %d'%(clock,frame,floor,ceiling)]
    def ts(self,i):return (self.base+self.frame*i)%(1<<32)
    def send(self,i,at,delay,ssrc=None,marker=0,ts=None):
        """Frame i leaves at `at` ms and arrives `delay` ms later (None: lost)."""
        t=self.ts(i) if ts is None else ts
        self.sent[t]=(i,at,None if delay is None else at+delay)
        if delay is not None:self.events.append((int(round(at+delay)),0,'push %%d %d %d %d %d %d'%(self.ssrc if ssrc is None else ssrc,t,marker,i%251,self.frame//8)))
    def pops(self,start,stop,phase=7):
        t=start+phase
        while t<stop:self.events.append((int(round(t)),1,'pop %d'));t+=self.ms
    def play(self,binary):
        self.events.sort(key=lambda e:(e[0],e[1]))
        times=[]
        for at,kind,text in self.events:
            self.lines.append(text%at)
            if kind:times.append(at)
        self.lines.append('stats')
        out=run(binary,data=('\n'.join(self.lines)+'\n').encode(),timeout=120).decode().split('\n')
        rows=[tuple(map(int,l.split())) for l in out[:-2]]
        assert len(rows)==len(times),(len(rows),len(times))
        s=out[-2].split();names='received played lost late duplicate underruns skipped dropped resets'.split()
        self.ready=s[0]=='ready';self.stats=dict(zip(names,map(int,s[1:])))
        # (pop time, kind, timestamp, marker, first, length, ahead, target, depth)
        self.rows=[(t,)+r for t,r in zip(times,rows)]
        return self
    def played(self,since=0,until=1e18):return [r for r in self.rows if r[1]==1 and since<=r[0]<until]
    def concealed(self,since=0,until=1e18):return [r for r in self.rows if r[1] in (2,3) and since<=r[0]<until]
    def wait(self,row):return row[0]-self.sent[row[2]][2]
    def ordered(self):
        seq=[self.sent[r[2]][0] for r in self.played()]
        return all(a<b for a,b in zip(seq,seq[1:]))

class JitterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.binary=compile('tests/jitter.neo','jitter')
    def stream(self,sim,count,delay,start=0,first=0,interval=None):
        step=sim.ms if interval is None else interval
        for k in range(count):sim.send(first+k,start+k*step,delay(first+k))
        return sim
    def test_a_calm_network_plays_everything_at_the_floor(self):
        s=self.stream(Sim(),500,lambda i:50);s.pops(0,500*20+200);s.play(self.binary)
        self.assertEqual(len(s.played()),500);self.assertTrue(s.ordered())
        self.assertEqual((s.stats['lost'],s.stats['late'],s.stats['skipped'],s.stats['resets']),(0,0,0,0))
        self.assertEqual(s.concealed(until=500*20),[])
        waits=[s.wait(r) for r in s.played()]
        self.assertLessEqual(max(waits),40);self.assertGreaterEqual(min(waits),0)
        self.assertEqual({r[7] for r in s.played()},{20})
        self.assertTrue(all(r[5]==20 and r[4]==s.sent[r[2]][0]%251 for r in s.played()))
    def test_jitter_raises_the_delay_until_frames_arrive_in_time(self):
        r=random.Random(11);s=self.stream(Sim(),1500,lambda i:40+r.uniform(0,80));s.pops(0,30000);s.play(self.binary)
        self.assertTrue(s.ordered())
        late=len(s.concealed(since=5000,until=29000));self.assertLess(late,25,s.stats)
        targets=[r[7] for r in s.rows if 5000<=r[0]<29000]
        self.assertGreaterEqual(min(targets),70);self.assertLessEqual(max(targets),120)
        self.assertLess(s.stats['late'],30)
    def test_the_delay_comes_back_down_when_the_network_calms(self):
        r=random.Random(5);s=self.stream(Sim(),2000,lambda i:30+(r.uniform(0,150) if i<500 else 0));s.pops(0,40000);s.play(self.binary)
        self.assertTrue(s.ordered())
        early=[s.wait(x) for x in s.played(since=5000,until=10000)];end=[s.wait(x) for x in s.played(since=34000,until=39000)]
        self.assertGreater(sum(early)/len(early),60)
        self.assertLessEqual(max(end),60);self.assertEqual(s.rows[-10][7],20)
        self.assertGreater(s.stats['skipped'],3)
        self.assertEqual(s.concealed(since=20000,until=39900),[])
    def test_a_sudden_burst_is_absorbed_within_seconds(self):
        r=random.Random(3);s=self.stream(Sim(),1500,lambda i:30+(r.uniform(0,120) if i>=500 else 0));s.pops(0,30000);s.play(self.binary)
        self.assertTrue(s.ordered())
        self.assertGreater(len(s.concealed(since=10000,until=12000)),0)
        self.assertLess(len(s.concealed(since=16000,until=29900)),20,s.stats)
        self.assertGreaterEqual(s.rows[-10][7],100)
    def test_lost_packets_are_concealed_once_each_and_offer_the_next_frame(self):
        r=random.Random(9);gone={i for i in range(5,990) if r.random()<0.1}
        s=self.stream(Sim(floor=60),1000,lambda i:None if i in gone else 40);s.pops(0,1000*20+400);s.play(self.binary)
        self.assertTrue(s.ordered());self.assertEqual(len(s.played()),1000-len(gone))
        lost=[x for x in s.rows if x[1]==2];named=[(x[2]-1000)//160 for x in lost]
        # 60 ms holds three frames: a loss is named (kind 2) unless it ends a run that emptied the buffer.
        deep={i for i in gone if (i-1 in gone and i-2 in gone) or (i-1 in gone and i+1 in gone) or (i+1 in gone and i+2 in gone)}
        self.assertEqual(len(named),len(set(named)));self.assertLessEqual(set(named),gone);self.assertLessEqual(gone-set(named),deep)
        for x in lost:
            i=(x[2]-1000)//160
            self.assertEqual(x[6],-1 if i+1 in gone else (i+1)%251)
        self.assertEqual((s.stats['late'],s.stats['duplicate']),(0,0))
        # Every loss is concealed; a wait may add a frame or two.
        self.assertIn(len(s.concealed(until=1000*20))-len(gone),(0,1,2))
    def test_reordered_and_repeated_packets_play_once_in_order(self):
        r=random.Random(2);s=Sim(floor=80)
        for i in range(600):
            s.send(i,i*20,30+(45 if i%7==3 else 0))
            if i%10==4:s.events.append((i*20+33,0,'push %%d 7 %d 0 %d 20'%(s.ts(i),i%251)))
        s.pops(0,600*20+400);s.play(self.binary)
        self.assertTrue(s.ordered());self.assertEqual(len(s.played()),600)
        self.assertEqual((s.stats['duplicate'],s.stats['lost'],s.stats['late']),(60,0,0))
    def test_timestamps_wrap(self):
        s=self.stream(Sim(base=(1<<32)-160*50-3),300,lambda i:25);s.pops(0,300*20+200);s.play(self.binary)
        self.assertEqual(len(s.played()),300);self.assertTrue(s.ordered());self.assertEqual((s.stats['lost'],s.stats['resets']),(0,0))
        self.assertEqual(s.concealed(until=300*20),[])
    def test_a_pause_in_the_stream_goes_quiet_and_resumes(self):
        s=Sim();self.stream(s,100,lambda i:30)
        for k in range(100):s.send(250+k,5000+k*20,30,marker=1 if k==0 else 0)
        s.pops(0,7400);s.play(self.binary)
        self.assertEqual(len(s.played()),200);self.assertTrue(s.ordered())
        gap=[x[1] for x in s.rows if 2100<=x[0]<5000]
        self.assertLessEqual(gap.count(3),12);self.assertGreaterEqual(gap.count(0),120);self.assertEqual(gap.count(2),0)
        self.assertEqual(s.concealed(since=5100,until=6900),[])
        self.assertEqual([x[3] for x in s.played() if x[2]==s.ts(250)],[1])
    def test_a_new_source_starts_over(self):
        s=Sim();self.stream(s,100,lambda i:30)
        for k in range(100):s.send(k,2000+k*20,30,ssrc=99,ts=900000+160*k)
        s.pops(0,4300);s.play(self.binary)
        self.assertEqual(s.stats['resets'],1)
        self.assertEqual(len([x for x in s.played() if x[2]>=900000]),100)
    def test_sender_clock_drift_is_absorbed(self):
        for interval,name in ((19.98,'fast'),(20.02,'slow')):
            s=self.stream(Sim(),6000,lambda i:30,interval=interval);s.pops(0,119000);s.play(self.binary)
            self.assertTrue(s.ordered(),name)
            waits=[s.wait(x) for x in s.played()]
            self.assertLessEqual(max(waits),110,name);self.assertLessEqual(len(s.concealed(until=118000)),12,(name,s.stats))
            if name=='fast':self.assertGreaterEqual(s.stats['skipped'],3,s.stats)
            else:self.assertGreaterEqual(s.stats['underruns'],3,s.stats)
    def test_a_stalled_network_drops_the_oldest_of_its_burst_and_recovers(self):
        # Two seconds of packets held up and delivered together, then a calm network.
        s=self.stream(Sim(ceiling=100),700,lambda i:(2000-i*20) if i<100 else 5);s.pops(0,700*20+200);s.play(self.binary)
        self.assertTrue(s.ordered());self.assertGreater(s.stats['dropped'],60)
        self.assertEqual(s.concealed(since=2100,until=13900),[])
        self.assertLessEqual(max(s.wait(x) for x in s.played(since=2500)),300)
        self.assertLessEqual(max(s.wait(x) for x in s.played(since=6000)),160)
        self.assertLessEqual(max(s.wait(x) for x in s.played(since=11500)),60)
    def test_other_frame_lengths(self):
        for clock,frame in ((48000,960),(48000,120),(16000,960),(48000,5760)):
            s=self.stream(Sim(clock=clock,frame=frame,floor=40),400,lambda i:20);s.pops(0,400*s.ms+300);s.play(self.binary)
            self.assertEqual(len(s.played()),400,(clock,frame));self.assertTrue(s.ordered())
            self.assertEqual((s.stats['lost'],s.stats['late'],s.stats['skipped']),(0,0,0),(clock,frame))
    def test_refused_arguments_and_time_running_backwards(self):
        for bad in ('new 500 160 20 400','new 8000 0 20 400','new 8000 1000 20 400','new 8000 160 50 40','new 8000 160 20 2001'):
            out=run(self.binary,data=(bad+'\npush 0 7 1000 0 1 20\npop 100\nstats\n').encode()).decode().split('\n')
            self.assertEqual(out[0].split()[0],'0',bad);self.assertEqual(out[1].split()[:2],['refused','0'],bad)
        out=run(self.binary,data=b'new 8000 160 20 400\npush 100 7 1000 0 1 20\nraw 50 7 1160 0 2 20\nraw 100 7 4294967296 0 3 20\npop 130\npop 90\nstats\n').decode().split('\n')
        self.assertEqual(out[0].split()[0],'1');self.assertEqual(out[1].split()[0],'0');self.assertEqual(out[2].split()[1],'1')
if __name__=='__main__':unittest.main()
